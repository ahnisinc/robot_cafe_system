#!/bin/bash
# 로봇 카페 ROS 환경 설정. 사용: source scripts/cafe_env.sh  (start_sim.sh 가 자동으로 불러옴)

CAFE_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CAFE_WS="$CAFE_ROOT/cobot1_ws"

SETUPS=("/opt/ros/${ROS_DISTRO:-jazzy}/setup.bash")
[ -n "$DOOSAN_WS" ] && SETUPS+=("$DOOSAN_WS/install/setup.bash")
SETUPS+=("$CAFE_WS/install/setup.bash")

for f in "${SETUPS[@]}"; do
    if [ ! -f "$f" ]; then
        echo "없음: $f  (scripts/setup_deps.sh 후 scripts/build.sh 실행, 또는 DOOSAN_WS 경로 확인)" >&2
        return 1 2>/dev/null || exit 1
    fi
    source "$f"
done

if [ -z "$DOOSAN_WS" ] && [ ! -d "$CAFE_WS/install/dsr_description2" ]; then
    echo "주의: 로봇 의존 패키지(doosan-robot2 등)가 빌드돼 있지 않습니다 → ./scripts/setup_deps.sh && ./scripts/build.sh" >&2
fi

if ! python3 -c "import DR_init" 2>/dev/null; then
    for d in "$CAFE_WS"/install/dsr_common2/lib/python3*/site-packages "${DOOSAN_WS:-/nonexistent}"/install/dsr_common2/lib/python3*/site-packages; do
        [ -f "$d/DR_init.py" ] && export PYTHONPATH="$d:$PYTHONPATH"
    done
fi

unset ROS_DISCOVERY_SERVER ROS_SUPER_CLIENT
export ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST
export ROS_DOMAIN_ID="${ROS_DOMAIN_ID:-9}"
cd "$CAFE_ROOT"
