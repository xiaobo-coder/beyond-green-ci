#!/bin/zsh
# Start a real run: zsh src/start.zsh <run-id> <precheck|main> <models> <cap-usd> [--resume]
# Checks AC power, the lint environment and the freeze (runner), then runs under caffeinate. Detach with screen.
set -u
S=${0:A:h:h}
RID=$1; SPLIT=$2; MODELS=$3; CAP=$4; shift 4
cd /tmp || exit 9
if ! pmset -g batt | grep -q "AC Power"; then echo "ABORT: not on AC power" | tee -a $S/runs/$RID.start.log; exit 3; fi
python3 -I ~/Documents/run-scripts/tools/lint_run/lint_run.py --config $S/run-lint-crosslayer.json --check-env >> $S/runs/$RID.start.log 2>&1
if [ $? -ne 0 ]; then echo "ABORT: lint environment check failed" | tee -a $S/runs/$RID.start.log; exit 4; fi
echo "$(date '+%F %T') start $RID $SPLIT $MODELS cap=$CAP $*" >> $S/runs/$RID.start.log
caffeinate -i -s /opt/homebrew/bin/python3.12 -I $S/src/runner.py --run-id $RID --split $SPLIT --models $MODELS --cap-usd $CAP "$@" >> $S/runs/$RID.log 2>&1
echo "$(date '+%F %T') exit $?" >> $S/runs/$RID.start.log
