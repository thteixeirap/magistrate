# Running a judge against a Chat Completions server

Keep the existing rubric and case set. Under the metric, choose a chat model
that accepts a **named function** in `tool_choice`. Plain text or JSON in
assistant content does not count as a verdict. A missing or malformed
`record_verdict` call leaves the case unscored.

Use `judge.provider: openai-compatible` and set `OPENAI_BASE_URL` to the API
root, including the version prefix. The default is `https://api.openai.com/v1`.
The adapter reads `OPENAI_API_KEY` unless you specify `judge.api_key_env`.
Use a key scoped to the selected endpoint. Live calls send case data to that
server and may incur charges.

For a self-hosted vLLM deployment, set `OPENAI_BASE_URL=http://127.0.0.1:8000/v1`
and select the model served there. The existing live runner requires a nonempty
key variable even for a server configured to ignore authentication.

For an external endpoint with a separate key, for example Deftrouter, set
`OPENAI_BASE_URL=https://api.deftrouter.com/v1` and supply the corresponding
environment variable named below.

```yaml
judge:
  provider: openai-compatible
  model: gpt-6.3-astra
  mode: live
  api_key_env: DEFTROUTER_API_KEY
```

Choose a separate recordings file per endpoint. The request hash includes
provider and model, but does not distinguish two servers serving the same
model name. Verify request shape offline with
`uv run pytest tests/judge/test_openai_compatible.py --no-cov`.
