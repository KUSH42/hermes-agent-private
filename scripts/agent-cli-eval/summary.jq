# Markdown summary of bench.sh results: jq -rs -f summary.jq results.jsonl
# Each cell except "Pass" is the median over the rounds of one agent and task; nulls are left out.
def median: map(select(. != null)) | sort
  | if length == 0 then null else (.[(length - 1) / 2 | floor] + .[length / 2 | floor]) / 2 end;
def cell: if . == null then "" elif type == "number" then . * 10 | round / 10 | tostring else tostring end;
def cols: ["wall_s", "client_s", "startup_s", "agent_cpu_s", "max_rss_mib", "requests", "tool_calls", "prompt_sum", "completion_sum"];

"| Task | Agent | Pass | " + (cols | join(" | ")) + " |",
"| --- | --- | --- |" + (cols | map(" --- |") | join("")),
(group_by([.task, .agent])[] as $runs
  | "| \($runs[0].task) | \($runs[0].agent) | \($runs | map(select(.pass)) | length)/\($runs | length) | "
    + (cols | map(. as $k | $runs | map(.[$k]) | median | cell) | join(" | ")) + " |"),
"",
"| Agent | Pass | Sum of median wall_s | Sum of median client_s | Sum of median prompt_sum |",
"| --- | --- | --- | --- | --- |",
(group_by(.agent)[] as $runs
  | ($runs | group_by(.task)) as $tasks
  | def total($k): $tasks | map(map(.[$k]) | median // 0) | add | cell;
  "| \($runs[0].agent) | \($runs | map(select(.pass)) | length)/\($runs | length) | \(total("wall_s")) | \(total("client_s")) | \(total("prompt_sum")) |")
