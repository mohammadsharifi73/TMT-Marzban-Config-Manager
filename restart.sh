#!/bin/bash
# Stops and starts all parts of TMTbot. Cron runs it after a reboot.
cd /TMTbot || exit 1
source venv/bin/activate
for part in monitoring TMTbot expired limiteder; do
    pkill -xf "python3 $part.py"
done
# an old part keeps its session file locked until it has ended
for i in {1..20}; do
    pgrep -xf "python3 (monitoring|TMTbot|expired|limiteder)\.py" > /dev/null || break
    sleep 0.5
done
pkill -9 -xf "python3 (monitoring|TMTbot|expired|limiteder)\.py"
for part in monitoring TMTbot expired limiteder; do
    nohup python3 "$part.py" >> nohup.out 2>&1 < /dev/null &
done
