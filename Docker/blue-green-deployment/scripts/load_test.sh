#!/usr/bin/env bash
# Zero-downtime proof: run this, then deploy in another terminal.
# Prints each response and a summary of versions served + failures.
N=${1:-300}; ok=0; fail=0
declare_counts=""
for i in $(seq 1 "$N"); do
  out=$(curl -s -m 2 -w ' %{http_code}' http://localhost:8080/ || echo " 000")
  code=${out##* }; body=${out% *}
  if [ "$code" = "200" ]; then ok=$((ok+1)); else fail=$((fail+1)); fi
  echo "$i $code $body"
  sleep 0.1
done | tee /tmp/bg_load.log | tail -n 5
echo "---- summary ----"
awk '$2=="200"{c[$3 $4 $5 $6]++} $2!="200"{f++} END{for(k in c)print c[k], k; print "failures:", f+0}' /tmp/bg_load.log
