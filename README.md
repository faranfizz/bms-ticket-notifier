# Avengers: Doomsday — MovieMax Kasaragod Alert

This repository checks the BookMyShow Avengers: Doomsday English 3D listing for **MovieMax Circle, Kasaragod**.

## What the checker is configured to do

- BookMyShow event: `ET00526289`
- Region page: Kasaragod
- Theatre filter: MovieMax
- Dates: 17–23 December 2026
- Check interval: every 30 minutes (GitHub Actions may start a scheduled run late)

It emails when a MovieMax screening first appears as bookable, or when a watched show has a meaningful change: showtime, screen/format, price, or availability. The first successful check also emails if MovieMax is already showing a bookable screening.

It does not buy tickets, select seats, or make payments.

## Email setup — two GitHub secrets

This version sends through your own iCloud Mail account. You do not need Resend or a separate sending domain.

### 1. Generate an Apple app-specific password

1. Open [account.apple.com](https://account.apple.com/) and sign in to your Apple Account.
2. Open **Sign-In and Security**.
3. Choose **App-Specific Passwords**.
4. Select **Generate an app-specific password**.
5. Give it a label such as `MovieMax alerts`.
6. Copy the generated password somewhere safe. You will only paste it into GitHub; do not send it to anyone.

Apple requires two-factor authentication to generate app-specific passwords. This is not your normal Apple Account password. See [Apple's instructions](https://support.apple.com/en-us/102654).

### 2. Add the two secrets to GitHub

1. Open this repository: [faranfizz/bms-ticket-notifier](https://github.com/faranfizz/bms-ticket-notifier).
2. Click **Settings**.
3. In the left sidebar, find **Secrets and variables**.
4. Click **Actions**.
5. Under the **Secrets** tab, click **New repository secret**.

Create the first secret:

- **Name:** `ICLOUD_EMAIL`
- **Secret:** your full iCloud email address

Click **Add secret**.

Create the second secret:

- **Name:** `ICLOUD_APP_PASSWORD`
- **Secret:** paste the app-specific password you just generated

Click **Add secret**.

Do not paste your normal Apple Account password. Do not put either secret into a code file or a GitHub variable.

### 3. Test your iCloud email first

1. Open the repository's **Actions** tab.
2. Select **BMS Ticket Checker** on the left.
3. Click **Run workflow**.
4. Leave the branch as `main`.
5. Find the option **Send a test email through your iCloud account** and set it to `true`.
6. Click the green **Run workflow** button.

This test sends one message to your iCloud inbox and does not contact BookMyShow. Check your inbox (and Junk folder). The workflow run should show whether the email was sent successfully.

### 4. Start the MovieMax check

After the test email arrives:

1. Return to **Actions → BMS Ticket Checker → Run workflow**.
2. Leave **Send a test email through your iCloud account** set to `false`.
3. Click **Run workflow**.

This starts a real BookMyShow check. The first successful check saves the baseline and sends an email if MovieMax already has a bookable Doomsday show. Later scheduled checks run every 30 minutes.

## Current limitations to verify

- The `KASA` API region code is provisional, based on BookMyShow's Kasaragod city route. Its coordinates/geohash are approximate city-centre values and have not yet been validated against the live API. The first run must confirm that BookMyShow accepts them.
- GitHub Actions may be blocked by BookMyShow or delayed by GitHub. A failed run does not count as a successful check and does not update the saved baseline.
- Only MovieMax in the Kasaragod region is configured. Other Kasaragod theatres, Kannur/Payyanur, and Mangaluru are not included yet.
- Only format/screen information returned by BookMyShow is reported. The checker does not infer a Doomsday screen from the theatre's general equipment specifications.

## Repository visibility

This repository is a fork of a public repository. GitHub does not allow a public fork to be made private by itself. The source currently contains no email password or API key. GitHub Actions secrets are stored separately from the source code.

## Main files

- `main.py`: BookMyShow checker, comparison logic, and iCloud email sender.
- `.github/workflows/bms-checker.yml`: scheduled/manual workflow.
- `bms_state.json`: saved baseline; currently reset for this movie.
