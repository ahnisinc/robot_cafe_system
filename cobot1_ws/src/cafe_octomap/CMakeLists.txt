cmake_minimum_required(VERSION 3.8)
project(cafe_octomap)

if(CMAKE_COMPILER_IS_GNUCXX OR CMAKE_CXX_COMPILER_ID MATCHES "Clang")
  add_compile_options(-Wall -Wextra -Wpedantic)
endif()

find_package(ament_cmake REQUIRED)
find_package(rclcpp REQUIRED)
find_package(sensor_msgs REQUIRED)
find_package(visualization_msgs REQUIRED)
find_package(octomap_msgs REQUIRED)
find_package(std_srvs REQUIRED)
find_package(tf2_ros REQUIRED)
find_package(cafe_interfaces REQUIRED)
find_package(octomap REQUIRED)

add_executable(octomap_node src/octomap_node.cpp)
target_include_directories(octomap_node PUBLIC
  ${OCTOMAP_INCLUDE_DIRS}
)
target_link_libraries(octomap_node
  ${OCTOMAP_LIBRARIES}
)
ament_target_dependencies(octomap_node
  rclcpp
  sensor_msgs
  visualization_msgs
  octomap_msgs
  std_srvs
  tf2_ros
  cafe_interfaces
)

install(TARGETS octomap_node
  DESTINATION lib/${PROJECT_NAME}
)

ament_package()
