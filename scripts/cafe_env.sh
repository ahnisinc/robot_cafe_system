#!/bin/bash
# 로봇 카페 ROS 환경 설정. 사용: source scripts/cafe_env.sh  (start_sim.sh 가 자동으로 불러옴)


CAFE_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DOOSAN_WS="${DOOSAN_WS:-$HOME/cobot2_ws}"

for f in "/opt/ros/${ROS_DISTRO:-jazzy}/setup.bash" \
         "$DOOSAN_WS/install/setup.bash" \
         "$CAFE_ROOT/cobot1_ws/install/setup.bash"; do
    if [ ! -f "$f" ]; then
        echo "없음: $f  (DOOSAN_WS 경로 확인 또는 scripts/build.sh 실행)" >&2
        return 1 2>/dev/null || exit 1
    fi
    source "$f"
done

if ! python3 -c "import DR_init" 2>/dev/null; then
    for d in "$DOOSAN_WS"/install/dsr_common2/lib/python3*/site-packages; do
        [ -f "$d/DR_init.py" ] && export PYTHONPATH="$d:$PYTHONPATH"
    done
fi

unset ROS_DISCOVERY_SERVER ROS_SUPER_CLIENT
export ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST
export ROS_DOMAIN_ID="${ROS_DOMAIN_ID:-9}"
cd "$CAFE_ROOT"
