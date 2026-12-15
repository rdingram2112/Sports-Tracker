# Sports Tracker

Pick the sport with the menu at the top right: **NBA**, **College Basketball**, **College Football**, **NFL** or **MLB**.






## Bracketology (college basketball)

Standings > **Bracketology** projects the 68-team NCAA tournament field from the NCAA's NET and this season's results, updated with the daily data:
- **Automatic bids** (one per conference, 32): the conference leader by conference record, then NET. Conference tournament champions aren't read yet, so the leader stands in until they're decided.
- **At-large bids** (36): the best remaining teams by a résumé score: NET rank, minus 1.5 per Quad 1 win and 0.5 per Quad 2 win, plus 3 per Quad 3 loss and 6 per Quad 4 loss (quadrants from the opponent's NET and the game site, as on team pages; games against non-Division I teams count only in the record).
- **Seeding**: an S-curve 1–68 by the same score. The First Four are the last four at-large teams and the four weakest automatic bids.
- **Regions** (East, South, Midwest, West): serpentine down the S-curve, then within each seed line the arrangement with the fewest same-conference teams in a region.
The page has a **Bracket / List** switch. Bracket draws the full tournament: the four regions in the corners (the overall No. 1 seed's region top left, meeting the No. 4 seed's region bottom left in the Final Four; No. 2 top right meets No. 3 bottom right), the projected first-round matchups, with lines through empty later rounds to the Final Four and national championship in the middle (nothing past the first round is filled in); FF marks a First Four slot. On phones it scrolls sideways. List shows the First Four, each region's first-round games (seed, NET, record), the bubble (last four in, first four out, next four out) and the full S-curve with Quad 1 records. It appears once the NCAA's NET for the season is out.
## Injuries (NBA)

NBA Matchups cards for today's and upcoming games end with each team's current injury report from ESPN: status (OUT, DTD for day-to-day, SUSP, and Q / DOUBT / PROB when listed), the player and the injury, Out first. Basketball box scores end with an **Injuries** section: for a live or upcoming game, ESPN's report with expected return dates; for a finished game, only the players on the report who didn't play in it, because ESPN keeps just the current report (someone hurt since then played that night, so he's left off). Did-not-play reasons such as a coach's decision stay under each team's box score. Tap any player for his page.
## Rolling net rating

Basketball team pages (NBA and college) open their **Team stats** tab with a chart of net rating over the season: each game's net rating (points scored minus allowed per 100 possessions; opponent- and venue-adjusted in college, like the team ratings) as a faint dot, and the average of the last 5 games as a line from game 5 on, shaded green above zero and red below. Hover or tap for a game's date, opponent, score, its net rating and the 5-game average; arrow keys step through games, and "Show as a table" lists every game.
## Back from a game

Tapping a player or team inside a game popup (from Live, Matchups, a team schedule or Favorites) opens their page, and **Back** returns to the page you were on with that game's popup open again on the same tab (Game, Plays or Box score) and scrolled to where you were. Closing the popup yourself (✕ or tapping outside) clears this, so it won't pop back up later.
## Search

The magnifying glass at the top of every tab (or `/` on a keyboard) searches every NBA, college basketball, NFL and college football team and player that has a page, and opens it. Matching ignores accents and punctuation and works on any part of a name ("shai", "gilgeous", "okst", "cowboys"). Whole-word matches rank above partial ones, then teams (the league you're on first), then players (pros before college, then by games played). The list comes from `data/search.json`, built by `scripts/build_search.py` at the end of each data update, and is downloaded only the first time you open search.

## NBA trailing stats

`index.html` shows every NBA team's stats over its last X games (5, 10, 15, the full season, or any number you type), each with the team's league rank for that window:

- **eFG%**: (FGM + 0.5 × 3PM) ÷ FGA (team stats)
- **TS%** (players): points ÷ (2 × (FGA + 0.44 × FTA)), shooting efficiency counting free throws (a trip to the line is about 0.44 of a shot)
- **rTS%** (players): TS% minus the league's TS% over the same games, in percentage points (+4.0 = four points better than average)
- **3P%**: 3PM ÷ 3PA
- **PC** (points created, players): points + the points his assists produced (each assisted basket's 2 or 3, from ESPN's play-by-play, saved per game in `data/<league>/astpts.json`)
- **OREB%**: offensive rebounds ÷ (own offensive + opponent's defensive rebounds), from the players' box-score lines; for players, the share of available offensive rebounds while on the floor = OREB × (team minutes ÷ 5) ÷ (minutes × (team OREB + opponent DREB)), with a percentile for players averaging 10+ minutes
- **FT rate** = FTA ÷ FGA and **TOV%** = turnovers per 100 possessions (teams: these replace FTA and TOV per game, so with eFG% and OREB% the team table shows the four factors as rates); **Pace** = possessions per game (ranked fastest first, no good/bad color)
- **Defense** (teams): Opp eFG%, Forced TOV% (opponent turnovers per 100 possessions) and Opp FT rate, plus steals and blocks per game. On phones it's its own group; on wider screens an Offense / Defense switch picks ratings + shooting + ball control or ratings + defense
- **FTA**: free throw attempts per game
- **TOV**: turnovers per game (rank 1 = fewest)

Percentages are totaled across the window rather than averaged game by game. Regular season only.

## Views

Use the menu at the top left to switch views (each has its own link):

- **Team stats** (`/`): the table above. Click a team to see its games in the window. On phones the columns are split into Ratings, Shooting and Hustle groups so each fits the screen.
- **Matchups** (`#matchups`): pick any game day of the season from the **Day** dropdown (ESPN's season calendar; the next week comes from the daily update with full betting lines, other days load from ESPN's scoreboard with final scores for finished games). Each game shows both teams' records, the betting line (spread, over/under, moneyline) and stats side by side. **Most exciting** orders the day by both teams' net-rating ranks (the average rank, plus a quarter of the gap so mismatches drop), e.g. #10 vs #15 comes before #30 vs #45. Cards show each team's offensive and defensive ratings (ORTG, DRTG, with league ranks) rather than the net rating; **Most exciting** still orders games by net-rating ranks.
- **Team pages** (`#team-<ABBR>`): tap a team in Team stats, Matchups, Live scores, Standings, a schedule or a player page. The header has the division standing, record, home/away, last 10 and net rating with its NBA rank, then Schedule / Team stats / Players tabs, the same as college basketball's team pages (without quadrants).
- **Player pages** (`#player-<ESPN id>`): open by tapping a player on the Players view or a name in a box score. Shows the player's photo and bio, a **Career / Game log / Contract** switch (Contract, NBA only: his salary every season of his career with the team that paid it and its share of that season's cap, this season and the years left on his deal with option years shaded, plus this season's pay, years left, money owed from now on, guaranteed money, career earnings and the contract notes; every NBA season with position percentiles for that season, or every game this season grouped by month, newest first, with date, opponent, result and his box score, an average row closing each month and a season average; on phones the game log has two groups, Box score (MIN, PTS, REB, AST, OREB, STL, BLK, TOV) and Shooting (FG, FG%, 3PT, 3P%, FT, FT%, eFG%; on phones each percentage sits under its makes-attempts)), and a shot chart by court zone (FG% and share of shots, colored against the league average) for this season, the last month or the last 2 weeks.
- **Live scores** (`#live`): today's and yesterday's games with quarter-by-quarter scores and team leaders. Tap a game for three tabs: **Game** (chance to win right now, the latest play and the five before it, a win-probability chart over the whole game with its biggest swing, and team stats side by side: shooting, rebounds, assists, steals, blocks, turnovers, points off turnovers, fast-break and paint points, fouls, largest lead, lead changes), **Plays** (full play-by-play by quarter or half, newest first, with a scoring-plays-only switch) and **Box score** (MIN, FG, 3PT, FT, PTS, REB, AST for every player; "Show all stats" adds STL, BLK, TOV and PF). It all refreshes every 30 seconds during a live game. The page fetches ESPN's scoreboard directly in the browser and refreshes every 30 seconds while the view is open.
- **Players** (`#players`): player leaders in MIN, TS%, rTS%, 3P rate, 3P%, FT rate, FT%, PTS, REB, OREB, AST, STL, BLK and TOV over the last week, 2 weeks, month or season, per game, **per 36 minutes** (players with 12+ minutes a game; minutes stay per game) or as totals, with each stat's percentile among players at the same position (G, F, C) as a thin bar underneath (green 80th+, red 20th and below; the number on hover or long-press). Per game lists players who played at least half of their team's games in that period, so injured players drop off. On phones the columns are split into Basics, Efficiency and Hustle groups. Tap a player to open his page. Headshots load from ESPN.
- **Leaders** (`#leaders`, NBA): pick a night to see everyone who played, with photo, team and opponent, minutes, PTS / PC (points created) / REB / AST / STL / BLK / TOV / FG% and shooting splits (FG, 3PT and FT made-attempted under the name); sorted by points, tap a column to re-sort or a player for his page.

- **Payroll** (`#payroll`, NBA): every team's salary commitments for this season against the league's cap figures (floor, cap, tax line, 1st and 2nd apron), each with a status badge (Under floor, Cap space, Over cap, Taxpayer, 1st apron, 2nd apron), a bar marking where the payroll sits between the lines, room or overage against each line, an estimated luxury-tax bill (non-repeater rates), number of contracts, dead money and next season's committed total; tap a column to sort. Tap a team for its salary sheet: every player's salary for each remaining season with option years shaded (blue for a player option, orange for a team option), % of the cap, guaranteed money left and contract notes, then dead money (waived or bought-out players), season totals and the team's two-way players. **Top salaries** ranks the league's 150 biggest salaries with % of cap, age, years left, total and guaranteed money left and options. `scripts/fetch_nba_payroll.py` (run daily) reads each team's contracts page on Basketball-Reference and matches the players to ESPN's rosters for photos and player pages, writing `data/nba/payroll.json`. It also reads each player's Basketball-Reference page for his salary in every past season (`data/nba/salary_history.json`; once per player, refreshed every 120 days, at most 60 pages a run). The cap figures are set by hand in the script's `CAP` table: add the new season's numbers each summer when the league announces them.

### Updating the data

A GitHub Action (`.github/workflows/update-nba.yml`) runs the fetch script every morning at 6:23am Eastern (and again at 3:23pm Eastern to refresh betting lines), commits any new games, and asks GitHub Pages to rebuild the site. Pages publishes straight from the `main` branch (Settings → Pages → Deploy from a branch → `main` / root), so any push to `main` also updates the site. You can also run it by hand from the repository's **Actions** tab ("Update NBA stats" → **Run workflow**).

To run it yourself:

```bash
python3 scripts/fetch_nba.py
```

This pulls final box scores from ESPN's public API into `data/nba/games.json`. It only downloads games it doesn't already have. It also keeps the data behind player pages: shot locations (`data/nba/shots/`, one file per month), league-wide stats for every season since 2003-04 (`data/nba/seasons/`, past seasons downloaded once), player bios (`data/nba/bios.json`) and each current player's career with percentiles (`data/nba/careers.json`).

Team logos live in `assets/logos/nba/` (a light and a dark version per team). To re-download them:

```bash
python3 scripts/fetch_logos.py
```

### Viewing locally

```bash
python3 -m http.server 8000
```

Then open http://localhost:8000.

## NFL

Pick **NFL** in the sport menu. It has the same views as college football (the same page code, reading `data/nfl/` instead of `data/cfb/`):

- **Team stats** (`#nflteams`): all 32 teams ranked across the league by points and yards, EPA per play/dropback/rush on offense and defense (raw or opponent-adjusted), success rates, and sack, pressure and havoc rates. Green is top 8, red bottom 8. The Success rate offense and defense groups include **3 & Out**: the share of drives that end in a punt without a first down (offense: lower is better; defense: forced, higher is better), from nflverse play-by-play for the NFL and CollegeFootballData.com play-by-play for college; drives that just run out the half or game don't count, and it isn't opponent-adjusted. The Points & yards group adds **AY %** (available yards: of the yards from where each drive started to the end zone, the share the offense covered; a touchdown covers them all, a punt, field goal try or turnover ends at the final snap) and **Opp AY %** (what the defense allowed, lower is better), from the same play-by-play; drives that run out the half or game are left out.
- **Leaders** (`#nflleaders`): pick a week and a position (QB, RB, WR, TE, EDGE, DL, LB, CB) to see everyone who played that week with his photo and stat line (QBs include CPOE, RBs scrimmage yards, WRs and TEs target and air-yard share), sorted by passing / rushing / receiving yards (sacks for EDGE and DL, tackles for LB and CB); tap a column to re-sort or a player for his page. EDGE is edge rushers and DL is interior linemen, split the same way as on Players. Built from the same per-game player data as the Players tables (nflverse play-by-play), so a week appears a day or two after its games.
- **Matchups** (`#nfl`): any week, with records, betting lines and both teams' stats side by side. Filter by division.
- **Players** (`#nflplayers`): an **All players / Rookies** switch (rookies from nflverse; ranks stay among all qualified players, and rookie QBs qualify on attempts per game played). QBs (passing YDS, YDS/G, TD, INT, EPA/DB, CPOE), RBs (rushing with total yards; scrimmage: touches, scrimmage yards, per game, yards per touch and total TDs; role; efficiency; receiving) and WRs/TEs (receiving; role with target share, air-yard share, **WOPR** and aDOT; efficiency with **RACR** and, in the NFL, **Y/RR**). WOPR (weighted opportunity rating) = 1.5 × target share + 0.7 × air-yards share, so volume and depth together; RACR = receiving yards ÷ air yards. Y/RR (yards per route run) uses estimated routes, since route charting isn't public: each game, his share of the team's offensive snaps (nflverse snap counts) times the team's dropbacks; it needs 50+ routes. Receiver success rate was dropped in its favor. College has no snap counts, so no Y/RR there. Receiver pages show both for the season. Tap a player for his page: bio with college and draft, this season's box scores and career by season with EPA (and, for quarterbacks, CPOE for every season since 2016; on narrow phones it sits under EPA/DB).
- **Team pages** (`#nflteam-<id>`), with record, division record and record against the spread, the overview, the schedule with lines and covers, and every player's stats.
- **Live scores** (`#nfllive`), with possession, down and distance, leaders and box scores, refreshed every 30 seconds.

"Stats from" works the same way, with **Division games only** in place of conference games.

`scripts/fetch_nfl.py` builds it all, and the daily GitHub Action runs it. Schedule, scores, records, yards, lines before kickoff, bios and career lines come from ESPN. Play-by-play comes from [nflverse](https://github.com/nflverse): EPA, win probability, air yards and expected completion % for every snap, plus closing lines for finished games and the IDs that link nflverse players to ESPN (for photos). Box-score totals count every play and match ESPN's official numbers. EPA and rate stats leave out garbage time (the offense's win probability under 5% or over 95%). Success uses the college yardage rule (50% of the yards to go on 1st down, 70% on 2nd, 100% on 3rd/4th). Past seasons' EPA for career tables is computed once from each season's nflverse play-by-play since 2016 (`data/nfl/pastepa.json`).

## Standings and rankings (every sport)

**Standings** is in the page menu for each sport, loaded straight from ESPN in the browser each time it opens (no daily update needed):

- **NBA** (`#standings`): East and West in playoff-seed order, with lines under 6th (playoffs) and 10th (play-in). W-L, GB, last 10 and streak, plus PCT, home, road, conference record and point differential on wider screens.
- **NFL** (`#nflstandings`): by division, with W-L-T, division record, point differential and streak (plus PCT, points for/against, home and road on wider screens). A **Division / Conference** switch shows each conference 1–16 by playoff seed (seeds 1–4 division leaders, 5–7 wild cards, a line at the cutoff).
- **College football and college basketball** (`#cfbstandings`, `#cbbstandings`): a **Standings** tab by conference (pick one or show all), with conference and overall records, AP ranks next to names, home/away and differential on wider screens; and a **Rankings** tab with each poll ESPN publishes (College Football Playoff, AP, Coaches), showing record, poll points with first-place votes, movement from the previous poll and others receiving votes. College football team names open their team pages.

**Recruiting** (`#cfbrecruit`, college football only): this cycle's and next year's classes (2027 and 2028 now). **Teams** ranks every school's class by 247-style points (all schools or one conference, keeping national ranks) with commits, 5★-4★-3★ counts and average rating; **Latest moves** lists dated commits, flips and decommitments; **Players** lists recruits by national rank with position, size, hometown, stars, rating and commitment, filterable by position and state, with search. Team pages add a **Recruiting** section: each class (rank, points, commits) and the transfer portal (incoming and outgoing; last offseason's until the next window opens). Built by `scripts/cfb_recruiting.py` from CollegeFootballData's 247Sports Composite data into `data/cfb/recruiting.json` on every update. Ratings, stars and rankings come from 247 (via CollegeFootballData), but **commitments come from ESPN's recruiting data** (`sports.core.api.espn.com`), which picks up flips within a day; CollegeFootballData can lag by weeks. Recruits are matched by name and home state (about 93%; the rest keep CollegeFootballData's commitment). ESPN doesn't publish commitment dates, so every update compares commitments with the last run (`data/cfb/recruit_moves.json`) and dates each commit, flip and decommitment it sees; they show on players ("Flipped from Ohio State · Dec 2") and in a **Latest moves** list. Signed recruits get a Signed badge after signing day. `data/cfb/recruit_overrides.json` is there for hand corrections if both sources are wrong. Until 247 finalizes a class, team points are worked out from the commits with 247's formula (rating minus 70, bell-curve weighted by order in the class; it matches 247's final 2026 points within about 1.5 places in the top 50).

**Top 25** (college football Standings): a card for every team in the chosen poll (Playoff Committee by default) with its record, record against teams ranked now, every loss, and its net EPA rank (with each opponent's net EPA rank beside it) — offensive minus defensive EPA per play, opponent-adjusted only with garbage time excluded, ranked among all FBS teams. Results come from `data/cfb/season.json`.

**Projected playoffs**: the NBA, NFL and college football Standings pages have a **Playoffs** tab with a bracket of the field as if the season ended today. Each is drawn as a real bracket (rounds side by side, joined by bracket lines; on phones it swipes sideways) and no results are projected: later rounds are "winner of" slots. The College Football Playoff bracket always uses the committee's rankings, never AP: ESPN's current list when it has them, otherwise the newest release the daily update saved from ESPN's data service (`data/cfb/cfp.json`), since some weeks the new AP poll comes out before the committee's. Before the committee's first release there's no projected field.

- **NBA**: East first round on top, West below: 1 vs the play-in 8 seed, 4 vs 5, 3 vs 6, 2 vs the play-in 7 seed, then conference semifinals, conference finals and the Finals. The play-in games (7 vs 8, 9 vs 10, then the loser of 7/8 vs the winner of 9/10) are shown above the bracket.
- **NFL**: ESPN's seeds 1–7 in each conference (division winners 1–4, the 1 seed on a bye), AFC on top and NFC below: Wild Card, Divisional (the NFL reseeds, so the 1 seed plays the lowest seed left), conference championships and the Super Bowl.
- **College Football Playoff**: drawn as a bracket (first round → quarterfinals → semifinals → national championship, with lines joining each pair) and no projected results: later rounds show "Winner 8/9", "Quarterfinal 1 winner" and so on. The 12-team field is the five highest-ranked conference champions (each conference's current leader, the better division leader where a conference has divisions) plus the seven highest-ranked other teams, seeded by the CFP rankings (AP before they're released); seeds 1–4 get byes and first-round games are at the higher seed. On phones the bracket swipes sideways. Once the committee sets the field, the tab shows the **actual bracket** from ESPN's CFP games instead of the projection: the real seeds and matchups, each round labeled by its bowl, conference champions marked, and scores and winners filled in as games finish (later rounds show the real teams once ESPN fills them in). Before that, a conference's champion in the projection is its title-game winner once that game is played, otherwise its standings leader.

## College basketball

Pick **College Basketball** in the sport menu. It has the same views as the NBA, for men's Division I (`#cbbstats`, `#cbbmatchups`, `#cbbplayers`, `#cbblive`, `#cbbplayer-<id>`):

- **Team stats**: every Division I team's trailing stats over the last X games, ranked among all Division I teams (games against non-Division I opponents count toward a team's numbers, but those opponents aren't ranked). Green is top 25, red bottom 25. AP rankings show beside team names.
- **Matchups**: any game day of the season, with records, lines and both teams' stats, by time or **Most exciting** (ordered by the NCAA's NET once this season's is out, otherwise by this site's opponent-adjusted net-rating ranks; each card shows both teams' NET). College cards show adjusted offensive and defensive ratings (ORTG, DRTG) in place of the net rating.
- **Players**: the same stats, periods and position percentile bars as the NBA.
- **Player pages**: bio (position, class, hometown), the same Career / Game log switch (college career with percentiles among players at the same position each season, or this season's games), a **Percentiles** card like the NBA's (without D-RAPM and DBPM; same players and percentiles as the Players board), and a shot chart compared with every Division I shot this season.
- **Live scores** with the same Game / Plays / Box score popup as the NBA (halves instead of quarters).

- **Team pages** (`#cbbteam-<ABBR>`; the header and quadrant records stay on top, then Schedule / Team stats / Players tabs): tap a team on Team stats, Matchups, Live scores (the team name; the rest of the card still opens the box score), Standings or Rankings, an opponent in a schedule, or the team line on a player page. At the top: AP rank, conference and standing, overall, conference and home/away/neutral records, and **Quad 1–4 records**. Then the full schedule (results, upcoming games with TV, and each game's quadrant), season team stats with Division I ranks, and every player's stats with the Players page's filters: last week / 2 weeks / month / season, per game or totals, Basics / Efficiency / Hustle on phones (all columns on wider screens), and any column to sort.

**Quadrants** follow the NCAA's rules: the opponent's NET rank by site (Quad 1 = 1–30 home, 1–50 neutral, 1–75 away; Quad 2 = 31–75 / 51–100 / 76–135; Quad 3 = 76–160 / 101–200 / 136–240; Quad 4 = the rest; non-Division I games don't count). The daily update reads the official NET from NCAA.com into `data/ncaab/net.json`; until this season's NET is released (usually early December) the page uses the site's own net-rating ranking as a stand-in and says so.

A **Show** menu narrows Team stats, Matchups, Players and Live scores to the Top 25, all of Division I, or one conference. On Players (college and NFL), a **Team** menu next to it narrows the table to one team; its list follows the conference or division picked in Show. Rank badges still compare each player with the whole league. An **Include players under the minimums** checkbox lists everyone who recorded a stat, with those below the usual qualifying minimum grayed out; ranks and percentile bars still compare against qualified players only (and stat-specific minimums like stop % or Y/RR still apply). Player pages always compare with qualified players.

`python3 scripts/fetch_nba.py ncaab` builds it (the daily GitHub Action runs it) into `data/ncaab/`. The files match the NBA's, except player pages: each team has one file with its players' bios and careers (`data/ncaab/teams/ABBR.json`), and shots are stored by team and month (`data/ncaab/shots/ABBR/YYYY-MM.json`), so a player page only downloads its own team's data. Team ratings (ORTG, DRTG, NET) are opponent-adjusted: each game's points per 100 possessions is fitted as league average + offense + opposing defense + home court (zero at neutral sites, which the update records from ESPN's scoreboard), over every game this season, and a game's adjusted rating removes the opponent and venue. Blowouts are dampened, as KenPom and Torvik do: each game's margin counts up to 25 points per 100 possessions, and the excess is split back between the two teams (so beating a weak team by 50 counts like beating it by about 25), for both the fit and each game's adjusted rating. The time window then picks which games count. Shooting and per-game stats aren't adjusted. League-wide season stats cover the last five seasons. ESPN's league-wide season lists tag every season with a player's current school, so each returning player's own ESPN stats page is read once for the school he was at each past season (`data/ncaab/season_teams.json`); transfers show the right school, logo and stats for every year.

## Defense (college and NFL)

On **Players**, switch **Offense | Defense**. Defense starts with **Edge rushers**, then **Interior DL**. Edge rushers are defensive ends and outside linebackers who play on the edge: in the NFL by PFF's position (ED or DI, from nflverse's player file, then Next Gen Stats', then DE/DT); in college DE, plus linemen listed only as DL who weigh under 275 lb (that cutoff matches the DE/DT labels about 93% of the time). Linebackers who mostly rush the passer (at least 0.8 pressures per game, and pressures at least 30% of their tackles) count as edge rushers too, which is how T.J. Watt and Micah Parsons show up even though they're listed as linebackers. Interior DL is tackles and nose tackles. Percentiles compare each group only with itself. Three stat sets:

- **Pass rush**: sacks (half sacks count 0.5), pressures (sacks plus QB hits that weren't sacks in the NFL; sacks plus QB hurries in college), pressures per game, hits or hurries, and sack % (the share of pressures that became sacks)
- **Run defense**: run tackles, stops (tackles that held the offense to an unsuccessful play, using the same yardage rule as success rate), stop % (stops per run tackle), and depth (the yards the runner had gained at the tackle; lower is better)
- **Overall**: tackles, solo tackles, TFL, passes defensed, forced fumbles

Tap a player for his page: bio, this season's box scores (TKL, SACK, TFL, PRESS, STOP, PD) and career by season with games played. Team pages also get a **Defensive line** table.

NFL numbers come from nflverse play-by-play, which lists every tackler, sack, hit, TFL, forced fumble and breakup (`scripts/fb_def.py`, `data/nfl/dls.json`). Tackles there count scrimmage plays only, so they run a little under official totals, which include special teams. College box-score numbers (tackles, sacks, TFL, breakups, hurries, interceptions) come from CollegeFootballData; stops and forced fumbles come from the play text, which names the tacklers (about 98% of tackles are matched to a player). College hurries depend on each stat crew, so pressures there are less consistent than the NFL's. Neither league has snap counts per pass rush, so these are totals and per-game numbers, not per-snap rates. Weeks are cached in `data/cfb/defgames.json`.

## College football

**Team stats** (`#cfbteams`): every FBS team ranked nationally, switching between Points & yards (PTS/G, OPP/G, YDS/G, OPP YDS), EPA offense and EPA defense (per play, per dropback, per rush). Sort by any column and filter to one conference. "Stats from" (season, last 3, last 5 or any number of games, and conference games only) is shared with Matchups. Every college football conference menu (Team stats, Players, Matchups, Live scores and Recruiting) also offers **Power 4** (SEC, Big Ten, ACC, Big 12) and **Group of 6** (American, Conference USA, MAC, Mountain West, Pac-12, Sun Belt). Notre Dame counts with the Power 4; other independents are in neither. On Matchups and Live scores a game matches if either team is in the group.

**Live scores** (`#cfblive`): this week's games straight from ESPN in the browser, refreshed every 30 seconds while games are on. Live games come first, showing quarter-by-quarter scores, who has the ball, down and distance (highlighted in the red zone), the last play, and passing, rushing and receiving leaders. Upcoming games show kickoff, TV and the line. Filter to Top 25 games, all FBS, or one conference. Tap a game to open it:

- **Game** (opens first): during a live game, the field and win probability; then the **latest play** (quarter, clock, down and distance) a **team stats** summary side by side (total, passing and rushing yards, 1st downs, 3rd down, red zone, turnovers, sacks allowed, possession; the better side in bold) and every **scoring play** by quarter with a TD/FG/safety badge and the running score. Finished games skip the latest play and show the team stats and scoring summary.
- **Drives**: the full play-by-play, drive by drive.
  The live field is drawn in both teams' colors with the line of scrimmage, the first-down line, the ball with the direction of play, and the current drive; underneath are the down and distance and the drive so far.
  Drives are listed newest first with their results; drives you open or close stay that way through the 30-second refreshes.
- **Box score**: a **win probability** chart (ESPN's win probability after every play, plotted on the game clock with the home team on top, scoring plays as dots you can tap, and the game's biggest swing), team stats side by side (college games add red zone TDs and scores, counted from the drives: trips are drives that ran a play inside the 20), plus passing, rushing and receiving for each team. "Show all stats" adds defense, interceptions, kicking and punting. Player names link to their pages.
- **Before kickoff**, a **Preview** with the line, records and both teams' stats with ranks.

NFL live scores work the same way.

**Team pages** (`#cfbteam-<id>`; tabs at the top: Overview, Schedule, Players and, for college, Recruiting, with your last pick remembered): tap a team in Team stats, on a matchup card, an opponent in a schedule, or the team name on a player page. Shows the team's ranking, record, conference record and record against the spread; an overview of offense and defense side by side (points, yards, 3rd down % and red zone TD %, EPA per play/dropback/rush, success rates, sack, pressure and havoc rates) with national ranks; the full schedule with results, betting lines and whether they covered; and passing, rushing and receiving stats for every player (tap one for their page). The overview and player stats follow the "Stats from" filters.

3rd down % comes from each game's ESPN box score. Red zone TD % is touchdowns per trip inside the opponent's 20: for NFL games from ESPN's box score; for college (ESPN's college box scores have no red-zone line) from play-by-play, where a trip is a drive that ran a play inside the 20 and counts as a touchdown if it scored a rushing or passing TD. Both count every play (no garbage-time filter) and aren't opponent-adjusted. Team stats has a matching **3rd down & red zone** set.

Lines for games played before the site started saving them are filled in once from CollegeFootballData's closing lines.

**Matchups** (`#cfb`): pick any week of the season (‹ › or the week menu). Past weeks show final scores, the current week shows upcoming games with the betting line (spread, over/under, moneyline), and future weeks fill in as ESPN posts them. Rankings are ESPN's for each game (CFP once released, AP before). Filter to Top 25 games or any conference.

Each card compares the two teams' points and total yards per game, scored and allowed, with national ranks among FBS teams. "Stats from" limits those to the whole season or each team's last 3 or 5 games, and optionally conference games only; they count games played before the selected week.

From CollegeFootballData.com play-by-play (garbage time excluded) the script also counts, per team-game: success rate (the site shows overall success; the early/late and standard/passing-down splits are kept in the data but not shown); sack rate; pressure rate (sacks plus dropbacks the stat crew noted as hurried or hit, so it undercounts and varies by crew); and havoc rate. Each week's plays are downloaded once (`data/cfb/playstats.json`). Team stats has Success and Pressure & havoc column sets, and matchup cards have matching sections (pick which with **Card stats**).

**Players** (`#cfbplayers`): tap a quarterback to open his page (`#cfbqb-<id>`): photo and bio, this season's box scores (CMP/ATT, yards, TD, INT, EPA/DB, CPOE, rushing) and career stats by season at every school, with EPA/DB. Careers come from ESPN and CollegeFootballData via `cfb_qb.build_careers` (`data/cfb/qbcareers.json`, refreshed weekly). Quarterbacks with YDS/G, TD, INT, EPA per dropback (sacks included, garbage time excluded) and CPOE, ranked among QBs with at least 15 attempts per team game, using the same Stats from filters (each team's last X games, conference games only). Built by `scripts/cfb_qb.py` from CollegeFootballData box scores and play-by-play; CPOE uses a completion model from every pass this season (depth, direction, down, distance, field position). Writes `data/cfb/qbs.json`, caching each week in `data/cfb/qbgames.json`.

**Running backs** (Players → Position → RB): backs with at least 6 carries per team game in the period, with four column sets (pick with the second menu; on phones each set fits the screen):

- **Rushing**: carries, rushing yards, YDS/G, yards per carry, TD
- **Scrimmage**: touches (carries + catches), scrimmage yards (rushing + receiving), scrimmage yards per game, yards per touch, total TDs
- **Role**: carry share (of the team's runs), red-zone carries (inside the 20), goal-line carries (inside the 5), short-yardage conversion (3rd/4th and 2 or less)
- **Efficiency**: EPA per rush, success rate, explosive rate (12+ yards), stuff rate (0 or fewer yards; fewer is better) and highlight yards per opportunity (yards beyond the first 4 on runs of 4+, a measure of what the back adds past the line)
- **Receiving**: targets, catches, yards, TD, EPA per target

Tap a back for his page (`#cfbrb-<id>`): bio, this season's box scores (rushing, EPA, success, catches/yards) and career stats by season with EPA per rush. Built by `scripts/cfb_rb.py` from CollegeFootballData box scores, rosters and play-by-play (garbage time excluded for the efficiency stats); writes `data/cfb/rbs.json`, caching each week in `data/cfb/rbgames.json`, with careers in `data/cfb/rbcareers.json` (refreshed weekly).

**Wide receivers and tight ends** (Players → Position → WR or TE, ranked separately): receivers with at least 3 targets per team game (tight ends 2), with three column sets:

- **Receiving**: targets, catches, receiving yards, YDS/G, TD
- **Role**: target share, air-yard share, aDOT (average depth of target), red-zone targets, 20+ yard catches
- **Efficiency**: catch rate, yards per target, yards after catch per catch, EPA per target, success rate per target

College play-by-play has no air-yards field, so `scripts/cfb_wr.py` reads where each pass was caught or thrown from the play text ("caught at WSU45", "thrown to OhioSt30"), working out which team each abbreviation belongs to from the spots where plays ended. About 98% of targets get air yards. Tap a receiver for his page (`#cfbwr-<id>`): bio, this season's box scores (targets, catches, yards, TD, aDOT, YAC, EPA) and career stats with EPA per target. Writes `data/cfb/wrs.json` (weeks cached in `data/cfb/wrgames.json`) and `data/cfb/wrcareers.json`.

EPA can be shown raw or **opponent-adjusted** (the default): `scripts/fetch_cfb.py` rates every offense and defense at once from per-game EPA (each game weighted by plays, home field included, ratings measured against an average FBS team), then stores each game's EPA adjusted for that opponent, so the page's period filters work on adjusted numbers too.

Cards also show EPA (expected points added) per play, per dropback and per rush for offense and defense, from [CollegeFootballData.com](https://collegefootballdata.com) with garbage time excluded. It needs a free API key stored as the repository secret `CFBD_API_KEY` (Settings → Secrets and variables → Actions); without it the last saved EPA (`data/cfb/epa.json`) is kept.

`scripts/fetch_cfb.py` writes `data/cfb/season.json` (every week's games plus a row per team per completed game). Box scores are downloaded once per game (`data/cfb/boxscores.json`), and the last betting line seen before kickoff is kept (`data/cfb/lines.json`) because ESPN removes lines once games start. The daily GitHub Action runs it each morning and mid-afternoon Eastern.

## Football percentiles

On the NFL and college football Players tables, the bar under each stat is a **percentile** among qualified players at that position (100th is the best; 90th beats 90% of them; ties count half), so higher is always better whichever way the stat runs — fewer interceptions, a lower passer rating allowed. Green is 80th and up, red 20th and below; the number shows on hover or long-press.

Football player pages have a **Percentiles** card for the player's position over his team's last 3 games, last 5 or the season, compared with the same qualified players as the Players tables: QB (passing with yards, TD and interceptions totals as well as per-game and rate stats, efficiency, rushing yards and TD), RB (rushing, efficiency, receiving), WR/TE (volume, role, efficiency; aDOT is gray because depth is style), DL (pass rush, run defense, overall), LB (run defense, coverage, pass rush, tackling) and CB/S (coverage, ball skills, tackling). Counting stats are per game. College leaves out the NFL-only charting stats, and rates with a minimum sample drop out over short stretches.

## Linebackers

**Defense → Linebackers** on the Players page (off-ball linebackers; pass-rushing linebackers are under Edge rushers), in three groups:
- **Run defense**: tackles, stops (tackles that left the offense with an unsuccessful play), stop % of run tackles, depth (yards the runner had gained at the tackle; lower is better), TFL. From nflverse play-by-play (NFL) or the play text (college).
- **Coverage** (NFL): targets when he was the defender, completion % and yards per target allowed, **passer rating allowed** on those throws, passes defensed, interceptions.
- **Pass rush**: sacks, pressures, pressures per game, QB hits (hurries in college), blitzes (NFL).
- **Tackling**: missed tackle % (NFL), solo tackles, forced fumbles.

Coverage, missed tackles, blitzes and defensive snaps come from Pro Football Reference's charting, which nflverse republishes (`pfr_advstats`, `snap_counts`). Rates need 20+ targets or 20+ tackle attempts. A linebacker's page adds a game log (tackles, stops, TFL, completions/targets and yards allowed, PD, missed tackles) and career coverage and missed tackles back to 2018. College covers run defense and tackling only; there's no public coverage charting for college.

## Cornerbacks and safeties

**Defense → Cornerbacks / Safeties** on the Players page:
- **Coverage** (NFL): targets, **targets per 100 snaps** (a low rate can mean quarterbacks avoid him), completion % and yards per target allowed, and **passer rating allowed**.
- **Ball skills**: passes defensed, interceptions, **forced incompletion %** (passes defensed per target, NFL), touchdowns allowed and **aDOT** (how deep the throws at him were) (NFL).
- **Tackling & penalties**: tackles, stops, missed tackle %, and **coverage penalties** (accepted pass interference, defensive holding and illegal contact) with the yards they gave up (NFL).

Positions come from the weekly snap counts (CB or S; nflverse often just says DB). Coverage, depth, missed tackles and snaps are Pro Football Reference's charting; penalties come from play-by-play (most are "no play" snaps). Rates need 20+ targets or 20+ tackle attempts. Player pages add a coverage game log (completions/targets, yards, TDs, PD, INT, flags) and career coverage back to 2018. College covers ball skills and tackling only.

## Accolades

Every player page (NBA, college basketball, NFL and college football) has an **Accolades** box next to the photo (beside it on phones, a third column on wider screens), loaded from ESPN's awards data in the browser: each award with how many times and which seasons, biggest first (MVPs, Finals/Super Bowl MVP and the Heisman, then player/rookie of the year awards, first teams, the rest). NFL and NBA players also list their college awards (Heisman, Davey O'Brien and so on). ESPN's NBA list is thorough (MVP, All-NBA, All-Defensive, All-Rookie, Finals and NBA Cup honors); its NFL list covers the league's major awards (MVP, Super Bowl MVP, Offensive/Defensive Player and Rookie of the Year, Comeback Player) but not Pro Bowls or All-Pro teams; college lists the national awards.

## NBA defense: D-RAPM and DBPM

The NBA Players page has a **Defense** group (steals, blocks, **D-RAPM**, **DBPM**), and NBA player pages have a **Percentiles** card (Scoring, Shooting, Playmaking, Rebounding, Defense) with a bar for each stat over the last week, 2 weeks, month or season, compared with exactly the same players as the Players board for that stretch: his position (G, F, C), per game, players who played half their team's games, and shooting percentiles only for 5+ shots a game (2+ threes or free throws for 3P% and FT%). D-RAPM and DBPM are season-only. The current season's line in the career table also uses the board's games and percentiles, so all three always agree. The card has a **Per game / Per 36** switch: per 36 shows what a player does in his minutes (so starters don't get green counting-stat bars just for playing more), compared with players averaging 12+ minutes; shooting percentages and rates don't change. Scoring shows TS% and rTS%; the career table shows both for every season (each against that season's league average; the career line against his seasons' averages weighted by his shots), and the team page's Players table has TS%, rTS% and Per 36 too. In the basketball Players tables the percentile under each number is a thin bar (green 80th+, red 20th and below; the exact percentile on hover or long-press). Both are points per 100 possessions saved compared with an average defender, for the whole season (positive is good).

- **D-RAPM** (defensive regularized adjusted plus-minus): `scripts/bb_lineups.py` rebuilds who was on the floor for every play from ESPN's play-by-play (substitutions name who came in and out; later periods' starters are whoever acts or is subbed out before being subbed in), splits each game into stints with each side's possessions and points, then fits a ridge regression over the season's stints that credits points allowed to the five defenders while accounting for all ten players. Stints are kept in `data/nba/stints/YYYY-MM.json`; results in `data/nba/defense.json`. Needs 300+ defensive possessions.
- **DBPM** (box-score estimate): steals, blocks and defensive rebounds per 100 possessions on the floor, weighted by a fit to this season's D-RAPM, then shifted so each team's players (by minutes) add up to how many points per 100 that team's defense saves against league average.

One season of plus-minus is noisy, so read D-RAPM alongside DBPM and the eye test. College basketball's Defense group shows steals and blocks for now.

## Team schedules

On every team page (all four sports), the result or start time in the schedule is a button: a finished or live game opens the game popup (box score, plays, win probability), and an upcoming game opens its matchup card (records, TV, line and both teams' stats).

## TV channels

Live scores, Matchups and the ★ page show where each game is on, from ESPN's broadcast listings: a national network alone when there is one (ESPN, TNT, NBC, ABC, FOX, Big Ten Network, or a national stream like ESPN+, Peacock or Prime Video), otherwise each team's local channel ("OKC: KSBI · BKN: DAZN (YES)"). Team apps are left out. A game ESPN lists no channel for says "Not listed by ESPN"; ESPN also drops some listings mid-game, so each game's channel is remembered once seen (with the saved schedule as a backup). The rule lives in `scripts/tv.py` (for the saved schedules) and `tvOf` in `index.html` (for live data).

## Favorites and push alerts

**Favorites** (the ★ tab, `#favs`): your teams in any league (preset: Dallas Cowboys, Oklahoma State football and basketball, Oklahoma City Thunder). Their games show first in Matchups and Live scores for that sport, under "★ Your teams", even when a filter (Top 25, a conference) would leave them out. The ★ page lists every favorite's game on a chosen day (3 days back to a week ahead) with live scores refreshed every 30 seconds; tap one for the game popup. Add teams there (any NBA, NFL, FBS or Division I team) or with the ☆ button on a team page, and pick each team's alerts: game start, end of each period (each quarter; halftime in college basketball) and final score. Favorites are saved in this browser.

**Push alerts** come from a free Cloudflare Worker (`worker/push-worker.js`). Every minute it checks each followed team's current game on ESPN (one small request per team, plus the game itself while it's on) and sends web push notifications: "OU at OKST is under way", "End of Q1: OU 3 – OKST 7", "Halftime: …", "Final: …". Period scores come from the line score, so an alert sent a minute late still shows the score at that moment. It writes to storage only when a game's state changes (about 8 times a game), well inside the free plan. The signing keys are created by the Worker on first use and kept in its storage, so there are no secrets to copy around. On iPhone, alerts need iOS 16.4+ and the site opened from the Home Screen.

Setting up the Worker (once):
1. Sign up at dash.cloudflare.com (free).
2. **Storage & Databases → KV → Create**: name it `ALERTS`.
3. **Workers & Pages → Create → Create Worker**: name it `sports-alerts`, **Deploy**, then **Edit code**, replace everything with `worker/push-worker.js`, and **Deploy**.
4. In the Worker's **Settings → Bindings → Add → KV namespace**: variable name `KV`, namespace `ALERTS`.
5. **Settings → Trigger events → Add → Cron triggers**: every minute (`* * * * *`).
6. Put the Worker's address (`https://sports-alerts.<account>.workers.dev`) in `PUSH_API` in `index.html`.
7. On the iPhone, open Sports Tracker from the Home Screen → ★ → **Turn on alerts** → **Send a test**.

(`worker/wrangler.toml` is there to deploy with Wrangler instead.)

## MLB

Pick **MLB** in the sport menu. The advanced numbers are FanGraphs' and Baseball Savant's, so they match what you'd see on those sites.

- **Live scores** (`#mlblive`): any day (‹ ›, or tap the date for a calendar), from MLB's Stats API: line score, inning, count, outs and runners for live games, probable pitchers before them, and winning, losing and saving pitchers after. Live games refresh every 30 seconds. Tap a game for three tabs: **Box score** (line score, batting and pitching lines with season AVG/OPS and ERA), **Statcast** (every batted ball from Savant's game feed, hardest-hit first, with exit velocity, launch angle, distance, xBA and bat speed; barrels highlighted; team totals with expected hits from xBA) and **Pitches** (each pitcher's mix: count, usage, average and max velocity, spin, induced vertical and horizontal break, whiffs, whiff % and CSW %). Tap a player for his page; **Back** reopens the game.
- **Team stats** (`#mlbteams`): all 30 teams ranked (green top 8, red bottom 8). **Overview**: record, run differential per game, Pythagorean record (Pythagenpat, from runs scored and allowed) and "luck" (wins above it), wRC+, FIP, batting and pitching WAR. **Batting**, **Pitching**, **Rotation** and **Bullpen** groups, for the season or the last 30 or 14 days.
- **Hitters** (`#mlbhitters`) and **Pitchers** (`#mlbpitchers`): leaderboards for the season or the last 30 or 14 days, filtered by position (hitters) or starters/relievers (pitchers) and by league, division or team. Each stat has a percentile bar among qualified players (pitchers: among starters or among relievers). Qualified: 3.1 plate appearances per team game; an inning per team game for starters, a third of one for relievers; a checkbox shows everyone else, grayed.
  - Hitter groups: **Standard** (PA, HR, R, RBI, SB, slash line, wRC+), **Value** (wRC+, wOBA, xwOBA, ISO, Off, BsR, Def, WAR), **Plate discipline** (BB%, K%, Chase %, Z-Swing %, Z-Contact %, Whiff %, SwStr %), **Batted ball** (EV, EV90, max EV, Barrel %, Hard-hit %, LA, GB %, Pull %, HR/FB), **Expected** (xwOBA, wOBA − xwOBA, xBA, xSLG, BABIP), **Bat tracking** (bat speed, squared-up %, blast %, sprint speed, OAA) and **Running & defense** (sprint speed, home to first, OAA, fielding runs prevented, arm strength, BsR, Def).
  - Pitcher groups: **Standard**, **Run prevention** (ERA, FIP, xFIP, SIERA, xERA, xwOBA allowed, WAR), **Strikeouts & whiffs** (K%, BB%, K−BB%, SwStr %, CSW %, Chase %, Whiff %, F-Strike %, Zone %), **Contact allowed** (EV, Barrel %, Hard-hit %, GB %, HR/FB, BABIP, LOB %) and **Stuff & pitch models** (Stuff+, Location+, Pitching+, fastball velocity, K−BB %, and gmLI for relievers).
  - Savant's sprint speed, OAA, arm strength and pitchers' xwOBA are season numbers, so they're blank in the 30- and 14-day windows.
- **Every major-leaguer since 1871** has a page and turns up in search: retired players show their career span, career WAR, last game and (where it applies) death, open on their best season by WAR, and keep the splits, game logs and box scores (handedness splits from about the 1950s, play-by-play patchier before about the 1950s too). The Negro Leagues seasons MLB recognizes (1920–48) are in FanGraphs' data, so they're included; a few players without an MLB id are left out.
- **Custom date ranges** on Hitters and Pitchers: any dates within one season from 2015 on, added up in the browser from MLB's Stats API (counting stats) and Baseball Savant's search grouped by player (xwOBA, xBA, xSLG, exit velocity, barrels, hard-hit, whiff, bat speed). FanGraphs-only stats aren't available for a custom range, so those columns are hidden; wRC+ is estimated from wOBA against the league in the same dates (not park-adjusted) and FIP uses a constant from the same dates.
- **vs left/right** splits on player pages (MLB's situational splits; no runs, steals or earned runs by hand).
- **Standings** (`#mlbstandings`): from ESPN. **Divisions** or **Wild card** (division leaders, then the wild-card race with games ahead of or behind the last spot). Both add runs scored and allowed, run differential and the Pythagorean record.
- **Playoffs** (the third Standings view): the postseason bracket from MLB's Stats API (Wild Card, Division Series, LCS, World Series, with seeds and series wins). Before the postseason it shows the seeds as if the season ended today. Tap a series to get its breakdown: a game-by-game log (score, extra innings, W/L/S pitchers; each game opens the box score, Statcast and pitches popup), series team totals, and every player's series batting and pitching lines added up from the games' box scores, one team at a time (or both together).
- **Player pages** (`#mlbplayer-<MLB id>`): bio from MLB's Stats API, links to his Savant and FanGraphs pages, **Savant-style percentile sliders** (red good, blue bad, for the season or the last 30 or 14 days) for hitting (wRC+, xwOBA, xBA, xSLG, ISO, exit velocity, EV90, barrels, hard-hit, bat speed, squared-up, chase, whiff, K, BB, sprint speed, BsR, OAA, arm, Def, WAR) and/or pitching (xERA, FIP, SIERA, xwOBA, K, whiff, chase, CSW, K−BB, BB, first-pitch strikes, contact allowed, fastball velocity, Stuff+, Location+, Pitching+, WAR), the pitch **arsenal** (usage, velocity, spin, induced vertical and arm-side break, Stuff+, run value and run value per 100, whiff %, put-away %, xwOBA and hard-hit % by pitch), a **Season** picker covering every year he played, **splits** for the season picked (by month, before and after the All-Star Game, and the postseason by round, added up from his game logs), a **Game log** tab (the regular season and postseason game by game, pitchers' decisions as W, L, SV, HLD, BS or ND, each game opening its box score), and a career table back to his debut (FanGraphs lines all the way back to 1871), oldest first, ending in a Career row (counting stats summed, official AVG/OBP/SLG and ERA, other rates weighted by PA or innings) and a **Career totals** table with MLB's official regular-season and postseason lines (H, 2B, 3B, HR, RBI, slash line; W-L, ERA, CG, SHO, SV, WHIP) plus career wRC+/FIP and WAR, with each season's rate stats shaded Savant-style by their percentile among that year's qualified players (the daily script works those out and stores them alongside the career lines). Two-way players get both sides.
- **Team pages** (`#mlbteam-<ABBR>`): record, run differential and Pythagorean record, where the team ranks in offense (wRC+), baserunning, defense, rotation and bullpen FIP and staff Stuff+, the next five and last ten games, and every hitter and pitcher's season.

`scripts/fetch_mlb.py` builds `data/mlb/` and runs in the daily GitHub Action: FanGraphs' leaderboards (season, last 30 days and last 14 days, ending at the last day with games; team totals with starters and relievers apart), Savant's sprint speed, outs above average, arm strength, pitcher expected stats and pitch arsenals, positions and handedness from MLB's Stats API, and records from ESPN. Past seasons' FanGraphs lines (1871 on, about 19 MB) are downloaded once into `data/mlb/past/`. Each season's percentiles are worked out against that year's qualified players, with qualification based on each team's own games (schedules ran from a few dozen games to 162). The career tables for all 21,000+ players are split into 100 files in `data/mlb/careers/`, and `data/mlb/people.json` lists everyone for search so a player page downloads one small file. If FanGraphs can't be reached the old files stay, so the site keeps the last good numbers. In the offseason the windows cover the last 30 and 14 days of the regular season. Live scores, box scores, game feeds, game logs and bios load straight from MLB and Savant in the browser.
