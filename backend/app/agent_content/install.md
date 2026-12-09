# Connect Easy Painter to your agent

Service: `{{MCP_URL}}` — remote Streamable HTTP with OAuth authorization-code + PKCE S256.

1. Add the service in your MCP client. Installation does not grant access.
2. Open the browser authorization flow, sign into Easy Painter, review the client name and callback address, and choose scopes, a per-image spending cap, and expiry.
3. Test `list_models` and `get_balance`. These checks are free. Do not generate an image merely to test connection unless the user requested it.
4. Optionally download the portable Skill: [easy-painter-skill.zip]({{ORIGIN}}/mcp/easy-painter-skill.zip). Inspect `easy-painter/SKILL.md`, then install it into the user's chosen skill directory. Do not overwrite an existing skill or alter unrelated configuration. Raw source: [SKILL.md]({{ORIGIN}}/mcp/skill/SKILL.md).

## Codex CLI

```bash
codex mcp add easy-painter --url '{{MCP_URL}}' --oauth-client-registration dcr
```

Use a current CLI with OAuth/DCR support. The add command starts browser authorization automatically. Once it prints `Successfully logged in.`, setup is complete; do not run `codex mcp login` immediately afterward. Only when authorization did not complete or you need to authorize again, run `codex mcp login easy-painter --oauth-client-registration dcr` separately. Each approved authorization creates an independent connection, even for the same client name. Manage unused connections on [the connection page]({{ORIGIN}}/mcp).

In the desktop/IDE MCP settings, adding the URL and authenticating is an alternative. Official setup: https://developers.openai.com/codex/mcp/

## Claude Code

```bash
claude mcp add --transport http easy-painter '{{MCP_URL}}'
```

Then use `/mcp` to authenticate. For Claude web/desktop use a custom remote connector if enabled for your account/workspace.

## DeepSeek Harness (dsh)

For dsh's MCP plugin without built-in OAuth, save this overlay as `easy-painter.yml`:

```yaml
- insert:
  - id: mcp-easy-painter
    name: '@deepseek-ai/dsh-mcp-client'
    config:
      serverName: easy_painter
      transport: stdio
      command: npx
      args: ['-y', 'mcp-remote@0.15.1', '{{MCP_URL}}', '--host', '127.0.0.1', '--transport', 'http-only']
      failOnStartupError: true
```

Run `dsh --profile headless --patch ./easy-painter.yml "List Easy Painter models and balance"`, or add the overlay to your usual profile. This requires Node.js/npm and a working dsh model login. The [mcp-remote bridge](https://github.com/punkpeye/mcp-remote) opens the browser for authorization and manages credential refresh locally; no token needs to be pasted into the overlay. Keep your existing profile configuration. If the shell resolves an older CLI than the desktop app, use the desktop app's installed CLI path.

## Cursor and other clients

Open [the connection page]({{ORIGIN}}/mcp) for the Cursor install link. Or merge this into the client's MCP configuration without replacing other entries:

```json
{"mcpServers":{"easy-painter":{"url":"{{MCP_URL}}"}}}
```

Clients must support remote HTTP MCP and OAuth; cloud-hosted clients cannot reach a local loopback endpoint. This server supports dynamic public-client registration (DCR), not URL-based client metadata fetching (CIMD).

## Tools and charges

- Free: `list_models`, `get_balance`, `estimate_cost(model,size,editing)`, `get_job(job_id)`.
- Paid: `generate_image(prompt,model,size,request_id,max_cost)` and `edit_image(source_job_id,prompt,model,size,request_id,max_cost)`; one image per request.
- Prices depend on enabled models and user-group pricing. Never hardcode prices. There is no daily spending limit or per-minute generation quota on the website, API or MCP, including existing connections. Short burst protection still rejects abnormal request floods. Each paid request checks the account balance, the connection’s per-job cap and max_cost; final failures refund reserved credits.
- Persist exact arguments and request_id before paid submission. For unknown results replay the identical call. Once a job ID is returned, wait the returned poll_after_seconds before the first get_job and between subsequent queries: 10 seconds initially, 15 seconds after 30 seconds elapsed, and 30 seconds after 120 seconds. Terminal jobs return null; stop polling. Avoid repetitive user updates while waiting. Do not create another paid request just because generation is slow.
- The connection page shows active grants by default, with 10 entries per page and inactive/all filters. It displays creation times and connection IDs so same-name grants can be distinguished. You can lower/increase the per-job cap or revoke a grant. Revocation blocks future calls, refresh and result links, but does not cancel already accepted jobs.
- First release: text-to-image, editing owned/unexpired generated images, status and balance. No arbitrary image URLs, local upload, SVG/PPTX conversion, data charts or browser-local canvas access.

## Troubleshooting

If public Markdown documentation works in a browser but a Python default client receives an empty 403, retry the read-only document request using a truthful application User-Agent such as `easy-painter-client/1.0`. This helps identify an upstream User-Agent restriction; these public documents do not require passwords or OAuth tokens. Do not weaken OAuth or site-wide protection to fetch documentation.

401: authorization/access expired or revoked; reconnect or refresh using the client. 403: missing scope or budget exceeded. 402: account credits insufficient. 409: request ID reused with different parameters. 429: request flood protection; pause before retrying the original request, preserving its ID and arguments. Do not auto-increase budgets or use a new request ID to evade these errors.

OAuth credentials are separate from website login tokens. Do not paste passwords or website JWTs into commands, URLs or agent prompts. Result download links are scoped to one job and grant, last at most five minutes, and cannot outlive original media expiry.
