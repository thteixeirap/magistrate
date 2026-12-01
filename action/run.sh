#!/usr/bin/env bash
# The Magistrate gate of a pull request (CI-01 to CI-03): run the suite on the base commit and on
# the workspace, compare, write the reports, comment on the PR and end with the gate's result.
#
# Every decision lives in the CLI; this script only orchestrates it, so it runs the same outside
# GitHub (the tests drive it on a temporary repository). Inputs come from the environment:
#
#   MAGISTRATE_CONFIG              suite config, relative to the repository root (required)
#   MAGISTRATE_BASE_SHA            commit to compare against (required, except when publishing)
#   MAGISTRATE_BASE_RUN            path of a run.json of the base commit (CI-04, the baseline the
#                                  main branch published): when the file exists it is the base
#                                  run, and the suite is not run on the base commit
#   MAGISTRATE_PUBLISH             true to run only the workspace and stop: no base, no compare,
#                                  no comment; the run.json is the baseline to publish (CI-04)
#   MAGISTRATE_MAX_COST_USD        cost budget of the whole execution, in USD (CI-05): the base
#                                  run gets all of it, the head what the base left (a reused base
#                                  spent nothing)
#   MAGISTRATE_HEAD_SHA            the PR's head commit (default HEAD; on pull_request, HEAD is
#                                  GitHub's merge commit, so the action passes the PR head)
#   MAGISTRATE_BASE_REF            base branch name, recorded in the base run.json
#   MAGISTRATE_HEAD_REF            head branch name, recorded in the head run.json
#   MAGISTRATE_PR                  pull request number, recorded in the head run.json
#   MAGISTRATE_JUDGE_MODE          live | replay | fake, passed to `magistrate run`
#   MAGISTRATE_MAX_CASES           cases listed in the Markdown report (default 20)
#   MAGISTRATE_HYBRID              true to run the head with --baseline <base run>, hybrid when the
#                                  target declares it (default true); anything else turns it off
#   MAGISTRATE_COMMENT             true to comment on the PR (default true)
#   MAGISTRATE_COMMENT_AUTHOR      login whose comment is edited (default github-actions[bot])
#   MAGISTRATE_FAIL_ON_REGRESSION  true to fail when a critical metric regressed (default true)
#   MAGISTRATE_OUT_DIR             where runs and reports go (default $RUNNER_TEMP/magistrate)
#   MAGISTRATE_BIN                 the CLI command (default `magistrate`)
#
# Outputs go to $GITHUB_OUTPUT and the report to $GITHUB_STEP_SUMMARY, when they are set.
# Exit codes: 0 gate passed (or no base run, or the gate is off); 1 the suite could not run;
# 3 a critical metric regressed; 4 the cost budget was exceeded (nothing is compared).
#
# Works with bash 3.2 (macOS): empty arrays are expanded as ${a[@]+"${a[@]}"} under `set -u`.

set -euo pipefail

say() { printf '%s\n' "$*" >&2; }
die() {
	say "::error::$*"
	exit 1
}
is_true() { [[ "$1" == "true" || "$1" == "True" || "$1" == "TRUE" ]]; }

config="${MAGISTRATE_CONFIG:-}"
base_sha="${MAGISTRATE_BASE_SHA:-}"
publish=false
is_true "${MAGISTRATE_PUBLISH:-false}" && publish=true
[[ -n "$config" ]] || die "the config input is required"
$publish || [[ -n "$base_sha" ]] || die "no base commit: this is not a pull_request event; pass base-sha"
[[ "$config" != /* ]] || die "config must be relative to the repository root: $config"

read -r -a magistrate <<<"${MAGISTRATE_BIN:-magistrate}"
max_cases="${MAGISTRATE_MAX_CASES:-20}"
out_dir="${MAGISTRATE_OUT_DIR:-${RUNNER_TEMP:-${TMPDIR:-/tmp}}/magistrate}"
root="$(git rev-parse --show-toplevel)"
head_sha="${MAGISTRATE_HEAD_SHA:-$(git -C "$root" rev-parse HEAD)}"
[[ -f "$root/$config" ]] || die "$config does not exist in the workspace"

mkdir -p "$out_dir"
out_dir="$(cd "$out_dir" && pwd)"
base_dir="$out_dir/base-worktree"
summary_md="$out_dir/report.md"
report_html="$out_dir/report.html"
comparison="$out_dir/comparison.json"
comment_md="$out_dir/comment.md"

cleanup() { git -C "$root" worktree remove --force "$base_dir" >/dev/null 2>&1 || true; }
trap cleanup EXIT

judge=()
[[ -z "${MAGISTRATE_JUDGE_MODE:-}" ]] || judge=(--judge-mode "$MAGISTRATE_JUDGE_MODE")

# CI-05: the CLI stops with 4 when the budget is exceeded; nothing is compared or commented.
budget_exceeded() {
	say "::error::the cost budget was exceeded on the $1 run (max-cost-usd: ${MAGISTRATE_MAX_COST_USD:-})"
	[[ -z "${GITHUB_OUTPUT:-}" ]] || echo "verdict=budget-exceeded" >>"$GITHUB_OUTPUT"
	exit 4
}

# The summary of `magistrate run --json` is kept in <side>/summary.json (its `spent_usd`).
spent_of() { sed -n 's/.*"spent_usd": *\([0-9.eE+-]*\).*/\1/p' "$out_dir/$1/summary.json" | head -n 1; }

run_suite() { # <side> <config path> <commit> <branch> <max cost or empty> [extra args...]
	local side="$1" path="$2" commit="$3" branch="$4" max_cost="$5" status=0
	shift 5
	local cost_args=()
	[[ -z "$max_cost" ]] || cost_args=(--max-cost-usd "$max_cost")
	say "==> $side: magistrate run -c $path"
	mkdir -p "$out_dir/$side"
	"${magistrate[@]}" run -c "$path" --out "$out_dir/$side/run.json" --json \
		--commit "$commit" --branch "$branch" ${judge[@]+"${judge[@]}"} \
		${cost_args[@]+"${cost_args[@]}"} "$@" >"$out_dir/$side/summary.json" || status=$?
	# The per-run summary in the job log (stderr: stdout of the script is for the caller).
	[[ ! -s "$out_dir/$side/summary.json" ]] || cat "$out_dir/$side/summary.json" >&2
	[[ "$status" -ne 4 ]] || budget_exceeded "$side"
	[[ "$status" -eq 0 ]] || die "magistrate run failed on the $side commit ($commit)"
}

budget="${MAGISTRATE_MAX_COST_USD:-}"

# --- publish (CI-04): the workspace only; its run.json is the baseline of the next pull requests
if $publish; then
	run_suite head "$root/$config" "$head_sha" "${MAGISTRATE_HEAD_REF:-}" "$budget"
	[[ -z "${GITHUB_OUTPUT:-}" ]] || printf 'verdict=published\nout-dir=%s\n' "$out_dir" >>"$GITHUB_OUTPUT"
	say "==> published: $out_dir/head/run.json"
	exit 0
fi

# --- base: the baseline the main branch published, or the same config path in a worktree of the
# base commit
has_base=false
base_spent=0
if [[ -n "${MAGISTRATE_BASE_RUN:-}" && -f "$MAGISTRATE_BASE_RUN" ]]; then
	say "==> base: reusing the published run $MAGISTRATE_BASE_RUN (no run on $base_sha)"
	mkdir -p "$out_dir/base"
	[[ "$MAGISTRATE_BASE_RUN" -ef "$out_dir/base/run.json" ]] ||
		cp "$MAGISTRATE_BASE_RUN" "$out_dir/base/run.json"
	has_base=true
else
	if ! git -C "$root" cat-file -e "$base_sha^{commit}" 2>/dev/null; then
		git -C "$root" fetch --no-tags --depth=1 origin "$base_sha" ||
			die "cannot fetch the base commit $base_sha"
	fi
	git -C "$root" worktree add --detach --force "$base_dir" "$base_sha" >/dev/null 2>&1 ||
		die "cannot check out the base commit $base_sha"

	if [[ -f "$base_dir/$config" ]]; then
		has_base=true
		run_suite base "$base_dir/$config" "$base_sha" "${MAGISTRATE_BASE_REF:-}" "$budget"
		base_spent="$(spent_of base)"
		base_spent="${base_spent:-0}"
	else
		say "==> base: $config does not exist at $base_sha; reporting the head run alone"
	fi
fi

# The head gets what the base left of the budget.
head_budget="$budget"
if [[ -n "$budget" ]]; then
	# The check is on the unrounded remainder; only the CLI argument is formatted.
	if awk -v b="$budget" -v s="$base_spent" 'BEGIN { exit !(b - s <= 0) }'; then
		budget_exceeded base
	fi
	head_budget="$(awk -v b="$budget" -v s="$base_spent" 'BEGIN { printf "%.12f", b - s }')"
fi

# --- head: the workspace
pr_args=()
[[ -z "${MAGISTRATE_PR:-}" ]] || pr_args=(--pr "$MAGISTRATE_PR")
baseline_args=()
if $has_base && is_true "${MAGISTRATE_HYBRID:-true}"; then
	# RUN-11: a target that declares hybrid reuses the base traces; others ignore the baseline.
	baseline_args=(--baseline "$out_dir/base/run.json")
fi
run_suite head "$root/$config" "$head_sha" "${MAGISTRATE_HEAD_REF:-}" "$head_budget" \
	${pr_args[@]+"${pr_args[@]}"} ${baseline_args[@]+"${baseline_args[@]}"}

# --- compare and gate
verdict=no-base
regressed=""
report_base=()
if $has_base; then
	report_base=(--base "$out_dir/base/run.json" --config "$root/$config")
	status=0
	"${magistrate[@]}" compare "$out_dir/base/run.json" "$out_dir/head/run.json" \
		--config "$root/$config" --json --fail-on-regression \
		>"$comparison" 2>"$out_dir/compare.err" || status=$?
	cat "$out_dir/compare.err" >&2
	case "$status" in
	0) verdict=passed ;;
	3)
		verdict=regressed
		# Metric names come from the config: code spans, without backticks or line breaks.
		# "gate failed: <reason>: a, b" lines; metric names come from the config, so they go in
		# code spans, without backticks.
		regressed="$(sed -n 's/^gate failed: //p' "$out_dir/compare.err" | tr -d '`\r' |
			sed -e 's/: \(.*\)$/: `\1`/' -e 's/, /`, `/g' | paste -sd ';' - | sed 's/;/; /g')"
		;;
	*) die "magistrate compare failed (exit $status)" ;;
	esac
fi
# The verdict first: a failure further down must not hide a regression.
[[ -z "${GITHUB_OUTPUT:-}" ]] || echo "verdict=$verdict" >>"$GITHUB_OUTPUT"

"${magistrate[@]}" report "$out_dir/head/run.json" --format md --max-cases "$max_cases" \
	${report_base[@]+"${report_base[@]}"} --out "$summary_md" || die "magistrate report (md) failed"
"${magistrate[@]}" report "$out_dir/head/run.json" --format html \
	${report_base[@]+"${report_base[@]}"} --out "$report_html" || die "magistrate report (html) failed"

# --- the comment: gate line, link to the workflow run (artifacts and HTML), the report
case "$verdict" in
passed) line="✅ **Gate passed**: no critical metric regressed." ;;
regressed) line="❌ **Gate failed**: ${regressed}." ;;
*) line="ℹ️ **No base run**: \`$config\` does not exist on the base commit; nothing to compare." ;;
esac
if [[ "$verdict" == regressed ]] && ! is_true "${MAGISTRATE_FAIL_ON_REGRESSION:-true}"; then
	line="$line (fail-on-regression is off)"
fi
{
	printf '### Magistrate · `%s`\n\n%s\n\n' "$config" "$line"
	if [[ -n "${GITHUB_SERVER_URL:-}" && -n "${GITHUB_REPOSITORY:-}" && -n "${GITHUB_RUN_ID:-}" ]]; then
		printf 'Base `%s` → head `%s` · [workflow run, runs and HTML report](%s/%s/actions/runs/%s)\n\n' \
			"${base_sha:0:7}" "${head_sha:0:7}" "$GITHUB_SERVER_URL" "$GITHUB_REPOSITORY" "$GITHUB_RUN_ID"
	else
		printf 'Base `%s` → head `%s`\n\n' "${base_sha:0:7}" "${head_sha:0:7}"
	fi
	cat "$summary_md"
} >"$comment_md"

[[ -z "${GITHUB_STEP_SUMMARY:-}" ]] || cat "$comment_md" >>"$GITHUB_STEP_SUMMARY"
if [[ -n "${GITHUB_OUTPUT:-}" ]]; then
	{
		echo "report-md=$comment_md"
		echo "report-html=$report_html"
		echo "comparison=$comparison"
		echo "out-dir=$out_dir"
	} >>"$GITHUB_OUTPUT"
fi

if is_true "${MAGISTRATE_COMMENT:-true}"; then
	comment_args=(--body-file "$comment_md" --key "$config")
	[[ -z "${MAGISTRATE_PR:-}" ]] || comment_args+=(--pr "$MAGISTRATE_PR")
	[[ -z "${MAGISTRATE_COMMENT_AUTHOR:-}" ]] || comment_args+=(--author "$MAGISTRATE_COMMENT_AUTHOR")
	"${magistrate[@]}" github comment "${comment_args[@]}" ||
		say "::warning::could not comment on the pull request; the gate result stands (see the job summary)"
fi

say "==> gate: $verdict"
if [[ "$verdict" == regressed ]] && is_true "${MAGISTRATE_FAIL_ON_REGRESSION:-true}"; then
	exit 3
fi
exit 0
