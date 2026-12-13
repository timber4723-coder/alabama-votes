# Rollout plan

## Phase 1: Set up (one sitting, about 30 minutes, phone only)
- [ ] Get a free API key at https://api.congress.gov/sign-up/ (arrives by email)
- [ ] GitHub website: create a **public** repo named `alabama-votes` (no README)
- [ ] Settings → Secrets and variables → Actions → new secret `CONGRESS_API_KEY`
- [ ] Settings → Pages → Source: **GitHub Actions**
- [ ] Termux: unzip, `gh auth login`, `gh auth setup-git`, push (exact commands in README.md)

## Phase 2: First data run (hands-off, 1–2 hours)
- [ ] Watch the **Actions** tab. A green check means success, a red X means send Claude the log.
- [ ] Site goes live at `https://YOUR-USERNAME.github.io/alabama-votes/`
- [ ] The **By issue** tab and bill summaries fill in over the next ~2 nights (lookups are spread out to stay under API limits)

## Phase 3: Verify before sharing (about 30 minutes)
- [ ] Spot-check 3 House and 3 Senate votes against their official records (tap "Official record" on each)
- [ ] Spot-check one member's "Missed votes" against their record on clerk.house.gov or senate.gov
- [ ] Compare the **Chain of command** chart to the official House and Senate leadership pages. Note any "Not listed yet" boxes.
- [ ] Compare one member's **Money** tab to their FEC page (link at the bottom of the tab)
- [ ] Search **By issue** for "guns" and "abortion". Open a bill and check its summary against Congress.gov.
- [ ] Open the site on your phone and a computer, in light and dark mode
- [ ] Tap **Report an error** to confirm the form opens (then close it without submitting)
- [ ] Send Claude anything that looks off

## Phase 4: Soft launch (1–2 weeks)
- [ ] Share with a few people you trust and ask: Is anything confusing? Does anything look slanted?
- [ ] Fix what they find

## Phase 5: New Congress check (week of January 5, 2027)
The 120th Congress starts January 3, 2027, with new members, new district lines, a Speaker election, and new committee assignments.
- [ ] Members page shows the new delegation (Barry Moore as a senator, the new District 1 representative)
- [ ] Chain of command shows the new Speaker and leaders (the volunteer data can lag a few days)
- [ ] Committees fill in (can take a few weeks for new assignments)
- [ ] Nothing red in the Actions tab

## Phase 6: Public launch
- [ ] Share the link publicly
- [ ] Optional: buy a domain and connect it (Settings → Pages → Custom domain), then set `REPO` in `assets/app.js`

## Ongoing
- **Weekly (2 minutes):** glance at Actions for red X's (GitHub also emails you) and at Issues for error reports
- **When an error is reported:** check it against the official source → fix or explain → comment and close
- **Every few months:** reread the How it works page. Update the "Last reviewed" date and anything that changed (like Senate rules).
- **Never** hand-edit files in `data/`. The nightly update overwrites them.

## Later ideas
- "Find your rep" by address (after the new district map is settled)
- Discord alerts for new votes (Sweet Martha could read `data/feed.xml`)
- Privacy-friendly visitor counter
