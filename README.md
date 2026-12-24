# github-to-discord-lambda

An AWS Lambda function in Python that posts to a Discord channel when a GitHub issue is opened.

GitHub webhook → Lambda function URL → Discord webhook

The function has no runtime dependencies. It verifies GitHub's signature on every request and ignores everything except newly opened issues.

## Setup

You need an AWS account with credentials configured, and the [AWS SAM CLI](https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/install-sam-cli.html).

1. **Create the Discord webhook.** In Discord, open the channel's settings → Integrations → Webhooks → New Webhook, then copy its URL.

2. **Generate a secret** for GitHub to sign its requests with. Use <https://www.catpassword.com/> to create a random password of at least 32 characters, and keep a copy for steps 3 and 4.

3. **Deploy.** Enter the webhook URL and the secret when prompted:

   ```bash
   sam deploy --guided
   ```

   SAM warns that the function has no authentication. Answer `y`: the function checks GitHub's signature itself. Note the `WebhookUrl` output.

4. **Create the GitHub webhook.** In the repository, go to Settings → Webhooks → Add webhook:
   - Payload URL: the `WebhookUrl` output
   - Content type: `application/json`
   - Secret: the secret from step 2
   - Events: "Let me select individual events", then only **Issues**

GitHub sends a ping straight away, which should show a 200 response under Recent Deliveries. Open an issue to test the whole path.

## Deploying with a zip instead of SAM

Every push runs the tests and, if they all pass, builds a zip for Lambda.

1. In the repository's Actions tab, open the latest "Build Lambda zip" run on `main` and download `github-to-discord-lambda` under Artifacts. Don't unzip it.
2. In the Lambda console, open the function's Code tab and choose Upload from → .zip file.

The zip works with Lambda's default handler, `lambda_function.lambda_handler`. GitHub deletes artifacts after 90 days by default; run the workflow again to get a new one.

## Troubleshooting

Check the webhook's Recent Deliveries tab in GitHub. You can redeliver failed requests from there; GitHub does not retry them automatically.

| Status | Meaning |
| --- | --- |
| 400 | The webhook content type is not `application/json` |
| 401 | The secret in GitHub does not match the deployed one |
| 502 | Discord rejected the message or was unreachable; see the function's CloudWatch logs |

The Discord URL and the secret are stored as Lambda environment variables, so anyone who can read the function's configuration in your AWS account can see them.

## Tests

```bash
pip install pytest
pytest
```
