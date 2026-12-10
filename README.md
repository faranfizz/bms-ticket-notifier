# BMS Ticket Notifier — Avengers: Doomsday

This fork is configured for the BookMyShow **Avengers: Doomsday English 3D** event at MovieMax Circle, Kasaragod.

## Monitoring configuration

- Event code: `ET00526289`
- Region slug: `kasaragod`
- Dates checked: 17–23 December 2026
- Cinema filter: MovieMax Circle (BookMyShow venue name contains “MovieMax”)
- Check schedule: every 30 minutes, subject to GitHub Actions scheduling delays

The first successful check silently saves the current listing as its baseline. Later checks email only for a newly bookable show/category, a date opening, a showtime or screen/format change, a price change, or a category becoming bookable again after being listed as sold out.

Alerts include the BookMyShow event-page link and the current showtimes returned by BookMyShow. The checker is read-only: it does not book tickets, choose seats, or make payments.

## One-time email setup

Open **Settings → Secrets and variables → Actions → New repository secret** and add:

| Secret name | Value |
|---|---|
| `RESEND_API_KEY` | Your Resend API key |
| `RESEND_TO_EMAIL` | Your iCloud inbox address |
| `RESEND_FROM_EMAIL` | An address on a domain verified in Resend |

The recipient is stored as a GitHub Secret rather than in the source code.

**Resend sender requirement:** its shared test sender, `onboarding@resend.dev`, only delivers to the email address associated with your Resend account. To send alerts to a different address, verify a domain you control in Resend and set `RESEND_FROM_EMAIL` to an address on that verified domain. See [Resend domain documentation](https://resend.com/docs/dashboard/domains/introduction).

## Start the checker

After adding the three secrets:

1. Open the repository's **Actions** tab.
2. Select **BMS Ticket Checker**.
3. Click **Run workflow**.

Scheduled checks then run automatically. GitHub may start scheduled workflows later than the exact cron time.

## Scope and limitations

- This version currently watches MovieMax in the Kasaragod BookMyShow region only. Other Kasaragod cinemas, Kannur/Payyanur and Mangaluru are not configured.
- It can report only the screen/format details that BookMyShow includes in its response. It will not infer a Doomsday auditorium or projection format from a cinema's general equipment specifications.
- The `KASA` API region code is a provisional candidate based on the BookMyShow `/kasa/` city route; the coordinates and geohash are approximate Kasaragod city-centre values. They have not yet been validated against the live API. A successful first Actions run is required to confirm the request. If BookMyShow rejects or blocks it, the run fails without advancing the saved state.
- GitHub Actions schedule timing is not exact.
- The repository is currently public. Change it to **Private** in GitHub Settings if you do not want its source visible publicly. Keep email credentials in GitHub Secrets.

## Main files

- `main.py`: BookMyShow request, English check, change detection, and email delivery.
- `.github/workflows/bms-checker.yml`: scheduled/manual GitHub Actions workflow.
- `bms_state.json`: saved comparison baseline, reset for this movie.
