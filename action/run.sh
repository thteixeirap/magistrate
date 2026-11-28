#!/usr/bin/env bash
# The Magistrate gate of a pull request (CI-01 to CI-03): run the suite on the base commit and on
# the workspace, compare, write the reports, comment on the PR and end with the gate's result.
#
# Every decision lives in the CLI; this script only orchestrates it, so it runs the same outside
# GitHub (the tests drive it on a temporary repository). Inputs come from the environment:
#
#   MAGISTRATE_CONFIG              suite config, relative to the repository root (required)
#   MAGISTRATE_BASE_SHA            commit to compare against (required)
#   MAGISTRATE_BASE_REF            base branch name, recorded in the base run.json
#   MAGISTRATE_HEAD_REF            head branch name, recorded in the head run.json
#   MAGISTRATE_PR                  pull request number, recorded in the head run.json
#   MAGISTRATE_JUDGE_MODE          live | replay | fake, passed to `magistrate run`
#   MAGISTRATE_MAX_CASES           cases listed in the Markdown report (default 20)
#   MAGISTRATE_COMMENT             true to comment on the PR (default true)
#   MAGISTRATE_FAIL_ON_REGRESSION  true to fail when a critical metric regressed (default true)
#   MAGISTRATE_OUT_DIR             where runs and reports go (default $RUNNER_TEMP/magistrate)
#   MAGISTRATE_BIN                 the CLI command (default `magistrate`)
#
# Outputs go to $GITHUB_OUTPUT and the report to $GITHUB_STEP_SUMMARY, when they are set.
# Exit codes: 0 gate passed (or no base run, or the gate is off); 1 the suite could not run;
# 3 a critical metric regressed.

set -euo pipefail

say() { printf '%s\n' "$*" >&2; }
die() {
	say "::error::$*"
	exit 1
}
is_true() { [[ "$1" == "true" || "$1" == "True" || "$1" == "TRUE" ]]; }

config="${MAGISTRATE_CONFIG:-}"
base_sha="${MAGISTRATE_BASE_SHA:-}"
[[ -n "$config" ]] || die "the config input is required"
[[ -n "$base_sha" ]] || die "no base commit: this is not a pull_request event; pass base-sha"
[[ "$config" != /* ]] || die "config must be relative to the repository root: $config"

read -r -a magistrate <<<"${MAGISTRATE_BIN:-magistrate}"
max_cases="${MAGISTRATE_MAX_CASES:-20}"
out_dir="${MAGISTRATE_OUT_DIR:-${RUNNER_TEMP:-${TMPDIR:-/tmp}}/magistrate}"
root="$(git rev-parse --show-toplevel)"
head_sha="$(git -C "$root" rev-parse HEAD)"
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

run_suite() { # <side> <config path> <commit> <branch> [extra args...]
	local side="$1" path="$2" commit="$3" branch="$4"
	shift 4
	say "==> $side: magistrate run -c $path"
	"${magistrate[@]}" run -c "$path" --out "$out_dir/$side/run.json" \
		--commit "$commit" --branch "$branch" "${judge[@]}" "$@" ||
		die "magistrate run failed on the $side commit ($commit)"
}

# --- base: the same config path, in a worktree of the base commit
if ! git -C "$root" cat-file -e "$base_sha^{commit}" 2>/dev/null; then
	git -C "$root" fetch --no-tags --depth=1 origin "$base_sha" ||
		die "cannot fetch the base commit $base_sha"
fi
git -C "$root" worktree add --detach --force "$base_dir" "$base_sha" >/dev/null 2>&1 ||
	die "cannot check out the base commit $base_sha"

has_base=false
if [[ -f "$base_dir/$config" ]]; then
	has_base=true
	run_suite base "$base_dir/$config" "$base_sha" "${MAGISTRATE_BASE_REF:-}"
else
	say "==> base: $config does not exist at $base_sha; reporting the head run alone"
fi

# --- head: the workspace
pr_args=()
[[ -z "${MAGISTRATE_PR:-}" ]] || pr_args=(--pr "$MAGISTRATE_PR")
run_suite head "$root/$config" "$head_sha" "${MAGISTRATE_HEAD_REF:-}" "${pr_args[@]}"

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
		regressed="$(sed -n 's/^gate failed: critical metric regressed: //p' "$out_dir/compare.err" |
			tr -d '`\r\n' | sed 's/, /`, `/g')"
		regressed="\`$regressed\`"
		;;
	*) die "magistrate compare failed (exit $status)" ;;
	esac
fi

"${magistrate[@]}" report "$out_dir/head/run.json" --format md --max-cases "$max_cases" \
	"${report_base[@]}" --out "$summary_md" || die "magistrate report (md) failed"
"${magistrate[@]}" report "$out_dir/head/run.json" --format html \
	"${report_base[@]}" --out "$report_html" || die "magistrate report (html) failed"

# --- the comment: gate line, link to the workflow run (artifacts and HTML), the report
case "$verdict" in
passed) line="✅ **Gate passed**: no critical metric regressed." ;;
regressed) line="❌ **Gate failed**: critical metric regressed: ${regressed}." ;;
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
		echo "verdict=$verdict"
		echo "report-md=$comment_md"
		echo "report-html=$report_html"
		echo "comparison=$comparison"
		echo "out-dir=$out_dir"
	} >>"$GITHUB_OUTPUT"
fi

if is_true "${MAGISTRATE_COMMENT:-true}"; then
	"${magistrate[@]}" github comment --body-file "$comment_md" --key "$config" ${MAGISTRATE_PR:+--pr "$MAGISTRATE_PR"} ||
		say "::warning::could not comment on the pull request; the gate result stands (see the job summary)"
fi

say "==> gate: $verdict"
if [[ "$verdict" == regressed ]] && is_true "${MAGISTRATE_FAIL_ON_REGRESSION:-true}"; then
	exit 3
fi
exit 0
