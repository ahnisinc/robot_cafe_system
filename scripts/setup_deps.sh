
set -e

EXT="$(cd "$(dirname "$0")/.." && pwd)/cobot1_ws/src/external"
mkdir -p "$EXT"

clone() {
    if [ -d "$EXT/$2/.git" ]; then
        echo "있음: $2"
    else
        git clone --depth 1 -b "$3" "$1" "$EXT/$2"
    fi
}

clone https://github.com/ROKEY-SPARK/doosan-robot2_jazzy.git doosan-robot2 main
clone https://github.com/ABC-iRobotics/onrobot-ros2.git onrobot-ros2 main
clone https://github.com/ROKEY-SPARK/m0609_rg2_integration.git m0609_rg2_integration jazzy

DSR_IMP="$EXT/doosan-robot2/dsr_common2/imp/DSR_ROBOT2.py"
sed -i 's/SetSingularityHandlingForce/SetSingularHandlingForce/g' "$DSR_IMP"
sed -i -E "s|^_srv_name_prefix([[:space:]]*)=[[:space:]]*''|_srv_name_prefix\1= 'dsr_controller2/'|" "$DSR_IMP"

for pkg in dsr_example2 dsr_gazebo2 dsr_mobile_wbc2 dsr_moveit2 dsr_tests; do
    [ -d "$EXT/doosan-robot2/$pkg" ] && touch "$EXT/doosan-robot2/$pkg/COLCON_IGNORE"
done
[ -d "$EXT/m0609_rg2_integration/src/m0609_rg2_moveit" ] && touch "$EXT/m0609_rg2_integration/src/m0609_rg2_moveit/COLCON_IGNORE"
[ -d "$EXT/m0609_rg2_integration/docker" ] && touch "$EXT/m0609_rg2_integration/docker/COLCON_IGNORE"

echo
echo "완료: $EXT"
echo "다음: ./scripts/build.sh"
