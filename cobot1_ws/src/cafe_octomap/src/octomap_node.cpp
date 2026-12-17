#include <algorithm>
#include <cmath>
#include <memory>
#include <mutex>
#include <sstream>
#include <string>
#include <vector>

#include <octomap/OcTree.h>
#include <octomap/octomap.h>
#include <octomap_msgs/conversions.h>
#include <octomap_msgs/msg/octomap.hpp>

#include <geometry_msgs/msg/point.hpp>
#include <rclcpp/rclcpp.hpp>
#include <sensor_msgs/msg/point_cloud2.hpp>
#include <sensor_msgs/point_cloud2_iterator.hpp>
#include <std_msgs/msg/color_rgba.hpp>
#include <std_srvs/srv/trigger.hpp>
#include <tf2_ros/buffer.h>
#include <tf2_ros/transform_listener.h>
#include <visualization_msgs/msg/marker.hpp>
#include <visualization_msgs/msg/marker_array.hpp>

#include <cafe_interfaces/srv/check_obstacle.hpp>

namespace
{

std_msgs::msg::ColorRGBA height_color(double z, double z_min, double z_max)
{
  std_msgs::msg::ColorRGBA c;
  c.a = 0.75f;
  double span = std::max(1e-3, z_max - z_min);
  double h = std::clamp((z - z_min) / span, 0.0, 1.0);
  // Blue-cyan (low / table) -> green -> yellow -> red (tall obstacles)
  if (h < 0.33) {
    double t = h / 0.33;
    c.r = 0.1f;
    c.g = static_cast<float>(0.35 + 0.55 * t);
    c.b = static_cast<float>(0.9 - 0.3 * t);
  } else if (h < 0.66) {
    double t = (h - 0.33) / 0.33;
    c.r = static_cast<float>(0.1 + 0.85 * t);
    c.g = 0.9f;
    c.b = static_cast<float>(0.6 - 0.5 * t);
  } else {
    double t = (h - 0.66) / 0.34;
    c.r = 0.95f;
    c.g = static_cast<float>(0.9 - 0.75 * t);
    c.b = 0.1f;
  }
  return c;
}

}  // namespace

class CafeOctomapNode : public rclcpp::Node
{
public:
  CafeOctomapNode()
  : Node("cafe_octomap"),
    tf_buffer_(this->get_clock()),
    tf_listener_(tf_buffer_)
  {
    resolution_ = this->declare_parameter<double>("resolution", 0.02);
    frame_id_ = this->declare_parameter<std::string>("frame_id", "base_link");
    sensor_frame_ = this->declare_parameter<std::string>("sensor_frame", "camera_color_optical_frame");
    cloud_topic_ = this->declare_parameter<std::string>("cloud_topic", "/vision/obstacle_cloud");
    excluded_topic_ = this->declare_parameter<std::string>("excluded_topic", "/vision/excluded_cloud");
    max_range_ = this->declare_parameter<double>("max_range", 1.5);
    exclude_padding_m_ = this->declare_parameter<double>("exclude_padding_m", 0.025);
    exclude_ttl_sec_ = this->declare_parameter<double>("exclude_ttl_sec", 2.0);
    obstacle_min_z_ = this->declare_parameter<double>("obstacle_min_z", 0.115);
    vis_min_z_ = this->declare_parameter<double>("vis_min_z", 0.0);
    vis_max_z_ = this->declare_parameter<double>("vis_max_z", 0.5);

    double prob_hit = this->declare_parameter<double>("prob_hit", 0.70);
    double prob_miss = this->declare_parameter<double>("prob_miss", 0.40);
    double clamp_min = this->declare_parameter<double>("clamping_min", 0.12);
    double clamp_max = this->declare_parameter<double>("clamping_max", 0.97);

    tree_ = std::make_unique<octomap::OcTree>(resolution_);
    tree_->setProbHit(prob_hit);
    tree_->setProbMiss(prob_miss);
    tree_->setClampingThresMin(clamp_min);
    tree_->setClampingThresMax(clamp_max);

    auto latched = rclcpp::QoS(1).transient_local().reliable();
    octomap_binary_pub_ = this->create_publisher<octomap_msgs::msg::Octomap>("/octomap_binary", latched);
    octomap_full_pub_ = this->create_publisher<octomap_msgs::msg::Octomap>("/octomap_full", latched);
    marker_pub_ = this->create_publisher<visualization_msgs::msg::MarkerArray>("/occupied_cells_vis_array", latched);

    cloud_sub_ = this->create_subscription<sensor_msgs::msg::PointCloud2>(
      cloud_topic_, rclcpp::SensorDataQoS(),
      std::bind(&CafeOctomapNode::onObstacleCloud, this, std::placeholders::_1));

    excluded_sub_ = this->create_subscription<sensor_msgs::msg::PointCloud2>(
      excluded_topic_, rclcpp::SensorDataQoS(),
      std::bind(&CafeOctomapNode::onExcludedCloud, this, std::placeholders::_1));

    check_srv_ = this->create_service<cafe_interfaces::srv::CheckObstacle>(
      "/octomap/check_obstacle",
      std::bind(&CafeOctomapNode::onCheckObstacle, this, std::placeholders::_1, std::placeholders::_2));

    clear_srv_ = this->create_service<std_srvs::srv::Trigger>(
      "/octomap/clear",
      std::bind(&CafeOctomapNode::onClear, this, std::placeholders::_1, std::placeholders::_2));

    RCLCPP_INFO(
      this->get_logger(),
      "cafe_octomap ready: resolution=%.3fm, cloud=%s, excluded=%s, frame=%s",
      resolution_, cloud_topic_.c_str(), excluded_topic_.c_str(), frame_id_.c_str());
  }

private:
  octomap::point3d lookupSensorOrigin()
  {
    try {
      auto tf = tf_buffer_.lookupTransform(frame_id_, sensor_frame_, tf2::TimePointZero);
      return octomap::point3d(
        static_cast<float>(tf.transform.translation.x),
        static_cast<float>(tf.transform.translation.y),
        static_cast<float>(tf.transform.translation.z));
    } catch (const std::exception &) {
      try {
        auto tf = tf_buffer_.lookupTransform(frame_id_, "link_6", tf2::TimePointZero);
        return octomap::point3d(
          static_cast<float>(tf.transform.translation.x),
          static_cast<float>(tf.transform.translation.y),
          static_cast<float>(tf.transform.translation.z));
      } catch (const std::exception &) {
        return octomap::point3d(0.35f, 0.0f, 0.45f);
      }
    }
  }

  void eraseExcludedLocked(const std::vector<octomap::point3d> & points)
  {
    if (points.empty()) {
      return;
    }
    const int pad_steps = std::max(0, static_cast<int>(std::ceil(exclude_padding_m_ / resolution_)));
    const float free_log = tree_->getClampingThresMinLog();
    for (const auto & p : points) {
      octomap::OcTreeKey center_key;
      if (!tree_->coordToKeyChecked(p, center_key)) {
        continue;
      }
      for (int dx = -pad_steps; dx <= pad_steps; ++dx) {
        for (int dy = -pad_steps; dy <= pad_steps; ++dy) {
          for (int dz = -pad_steps; dz <= pad_steps; ++dz) {
            octomap::OcTreeKey k(
              static_cast<octomap::key_type>(static_cast<int>(center_key[0]) + dx),
              static_cast<octomap::key_type>(static_cast<int>(center_key[1]) + dy),
              static_cast<octomap::key_type>(static_cast<int>(center_key[2]) + dz));
            if (auto * node = tree_->search(k)) {
              if (tree_->isNodeOccupied(node)) {
                tree_->setNodeValue(k, free_log, /*lazy_eval=*/true);
              }
            }
          }
        }
      }
    }
  }

  void onExcludedCloud(const sensor_msgs::msg::PointCloud2::SharedPtr msg)
  {
    std::vector<octomap::point3d> pts;
    pts.reserve(msg->width * msg->height);
    for (sensor_msgs::PointCloud2ConstIterator<float> ix(*msg, "x"), iy(*msg, "y"), iz(*msg, "z");
         ix != ix.end(); ++ix, ++iy, ++iz)
    {
      if (std::isfinite(*ix) && std::isfinite(*iy) && std::isfinite(*iz)) {
        pts.emplace_back(*ix, *iy, *iz);
      }
    }

    std::lock_guard<std::mutex> lock(mutex_);
    excluded_points_ = std::move(pts);
    excluded_stamp_ = this->now();
    eraseExcludedLocked(excluded_points_);
    tree_->updateInnerOccupancy();
  }

  void onObstacleCloud(const sensor_msgs::msg::PointCloud2::SharedPtr msg)
  {
    octomap::Pointcloud scan;
    for (sensor_msgs::PointCloud2ConstIterator<float> ix(*msg, "x"), iy(*msg, "y"), iz(*msg, "z");
         ix != ix.end(); ++ix, ++iy, ++iz)
    {
      if (std::isfinite(*ix) && std::isfinite(*iy) && std::isfinite(*iz)) {
        scan.push_back(*ix, *iy, *iz);
      }
    }

    const auto origin = lookupSensorOrigin();
    const auto now = this->now();

    std::lock_guard<std::mutex> lock(mutex_);
    if (scan.size() > 0) {
      tree_->insertPointCloud(scan, origin, max_range_, /*lazy_eval=*/true, /*discretize=*/true);
    }

    if (!excluded_points_.empty() && (now - excluded_stamp_).seconds() <= exclude_ttl_sec_) {
      eraseExcludedLocked(excluded_points_);
    }

    tree_->updateInnerOccupancy();
    publishAllLocked(now);
  }

  void publishAllLocked(const rclcpp::Time & stamp)
  {
    octomap_msgs::msg::Octomap bin_msg;
    bin_msg.header.frame_id = frame_id_;
    bin_msg.header.stamp = stamp;
    if (octomap_msgs::binaryMapToMsg(*tree_, bin_msg)) {
      octomap_binary_pub_->publish(bin_msg);
    }

    octomap_msgs::msg::Octomap full_msg;
    full_msg.header.frame_id = frame_id_;
    full_msg.header.stamp = stamp;
    if (octomap_msgs::fullMapToMsg(*tree_, full_msg)) {
      octomap_full_pub_->publish(full_msg);
    }

    visualization_msgs::msg::MarkerArray arr;
    visualization_msgs::msg::Marker clear_marker;
    clear_marker.header.frame_id = frame_id_;
    clear_marker.header.stamp = stamp;
    clear_marker.action = visualization_msgs::msg::Marker::DELETEALL;
    arr.markers.push_back(clear_marker);

    visualization_msgs::msg::Marker cubes;
    cubes.header.frame_id = frame_id_;
    cubes.header.stamp = stamp;
    cubes.ns = "octomap_obstacles";
    cubes.id = 0;
    cubes.type = visualization_msgs::msg::Marker::CUBE_LIST;
    cubes.action = visualization_msgs::msg::Marker::ADD;
    cubes.pose.orientation.w = 1.0;
    cubes.scale.x = resolution_;
    cubes.scale.y = resolution_;
    cubes.scale.z = resolution_;

    for (auto it = tree_->begin_leafs(), end = tree_->end_leafs(); it != end; ++it) {
      if (!tree_->isNodeOccupied(*it)) {
        continue;
      }
      if (it.getZ() < vis_min_z_) {
        continue;
      }
      geometry_msgs::msg::Point p;
      p.x = it.getX();
      p.y = it.getY();
      p.z = it.getZ();
      cubes.points.push_back(p);
      cubes.colors.push_back(height_color(p.z, vis_min_z_, vis_max_z_));
    }

    if (!cubes.points.empty()) {
      arr.markers.push_back(cubes);
    }
    marker_pub_->publish(arr);
  }

  void onCheckObstacle(
    const std::shared_ptr<cafe_interfaces::srv::CheckObstacle::Request> req,
    std::shared_ptr<cafe_interfaces::srv::CheckObstacle::Response> res)
  {
    const double cx = req->position[0] / 1000.0;
    const double cy = req->position[1] / 1000.0;
    const double cz = req->position[2] / 1000.0;
    const double radius = std::max(0.005, req->radius_mm / 1000.0);
    const double r2 = radius * radius;

    octomap::point3d bbx_min(
      static_cast<float>(cx - radius),
      static_cast<float>(cy - radius),
      static_cast<float>(std::max(cz - radius, obstacle_min_z_)));
    octomap::point3d bbx_max(
      static_cast<float>(cx + radius),
      static_cast<float>(cy + radius),
      static_cast<float>(cz + radius));

    int hits = 0;
    if (bbx_min.z() <= bbx_max.z()) {
      std::lock_guard<std::mutex> lock(mutex_);
      for (auto it = tree_->begin_leafs_bbx(bbx_min, bbx_max), end = tree_->end_leafs_bbx();
           it != end; ++it)
      {
        if (!tree_->isNodeOccupied(*it)) {
          continue;
        }
        double dx = it.getX() - cx;
        double dy = it.getY() - cy;
        double dz = it.getZ() - cz;
        if (dx * dx + dy * dy + dz * dz <= r2) {
          ++hits;
        }
      }
    }

    res->occupied = hits > 0;
    res->hit_voxels = hits;
    std::ostringstream oss;
    if (res->occupied) {
      oss << "장애물 감지 (" << hits << " 복셀, pos=["
          << req->position[0] << ", " << req->position[1] << ", " << req->position[2]
          << "] mm, r=" << req->radius_mm << " mm)";
    } else {
      oss << "장애물 없음";
    }
    res->message = oss.str();
  }

  void onClear(
    const std::shared_ptr<std_srvs::srv::Trigger::Request> /*req*/,
    std::shared_ptr<std_srvs::srv::Trigger::Response> res)
  {
    std::lock_guard<std::mutex> lock(mutex_);
    tree_->clear();
    excluded_points_.clear();
    publishAllLocked(this->now());
    res->success = true;
    res->message = "OctoMap 초기화 완료";
  }

  double resolution_;
  std::string frame_id_;
  std::string sensor_frame_;
  std::string cloud_topic_;
  std::string excluded_topic_;
  double max_range_;
  double exclude_padding_m_;
  double exclude_ttl_sec_;
  double obstacle_min_z_;
  double vis_min_z_;
  double vis_max_z_;

  std::mutex mutex_;
  std::unique_ptr<octomap::OcTree> tree_;
  std::vector<octomap::point3d> excluded_points_;
  rclcpp::Time excluded_stamp_{0, 0, RCL_ROS_TIME};

  tf2_ros::Buffer tf_buffer_;
  tf2_ros::TransformListener tf_listener_;

  rclcpp::Publisher<octomap_msgs::msg::Octomap>::SharedPtr octomap_binary_pub_;
  rclcpp::Publisher<octomap_msgs::msg::Octomap>::SharedPtr octomap_full_pub_;
  rclcpp::Publisher<visualization_msgs::msg::MarkerArray>::SharedPtr marker_pub_;
  rclcpp::Subscription<sensor_msgs::msg::PointCloud2>::SharedPtr cloud_sub_;
  rclcpp::Subscription<sensor_msgs::msg::PointCloud2>::SharedPtr excluded_sub_;
  rclcpp::Service<cafe_interfaces::srv::CheckObstacle>::SharedPtr check_srv_;
  rclcpp::Service<std_srvs::srv::Trigger>::SharedPtr clear_srv_;
};

int main(int argc, char ** argv)
{
  rclcpp::init(argc, argv);
  rclcpp::spin(std::make_shared<CafeOctomapNode>());
  rclcpp::shutdown();
  return 0;
}
