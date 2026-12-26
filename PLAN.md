# Dryline: build plan

The order of work and its current state. Priorities stay as in [SPEC.md](SPEC.md). How to work is in [AGENTS.md](AGENTS.md).

**Start given:** yes, by the author in the working session on 26 December 2026.

**Now:** milestones 0 to 6 are merged. Milestone 7 is ready for the beta, without what comes after it.

Milestones 0 to 3 make the first version that friends can use.

C1, C2, and C12 (free, cheap to run, English only) apply to every item. If an item names only a part of a requirement, that part is in brackets.

## 0. Foundation

- [x] 0.1 Project skeleton for backend and frontend, `make check`, and automatic checks on every push (QR16). Evidence: `make check` and the "Check" run on GitHub. Tests fail if the core imports anything outside itself, or if a test reaches the network.
- [x] 0.2 One container with settings from the environment, health endpoint, and logs without private data (C5, C6, QR11, QR24). Evidence: the "container" job on GitHub, and a test that sends failing and broken requests to the real server and searches its output. Settings so far: `PORT`, `DATA_DIR`, `WEB_DIR`, `MAP_PACKAGE_URL`. Not checked: starting it on a host's own server.
- [x] 0.3 Map package with routing data, road heights, fuel stations, and rest stops: build, checksum, and download at start from a configured address (C13, QR20). The automatic checks build and cache their own package and download it from a local server. The author decides later where it is published. Evidence: a real build from live downloads (2.5 GB of memory, about 80 s here), the 4 GB limit and the download in the "container" job, and tests for changed, broken off, oversized, and unreadable files. Three known heights were within 22 m.
- [x] 0.4 Routing in the app, with the 1.3 factor and at most three calculations at once (QR15). Evidence: tests with the real engine on a tiny made-up map, and load tests on the Swiss map. Not checked: whether the routes are good to ride.
- [x] 0.5 TORRES. tokens, font, and four themes (QR6, QR17). Evidence: theme tests, screenshots at 360 and 1280 px in all four themes, and no findings from axe. Only Chromium was checked, not Safari, Firefox, or a real phone.

**Gate:** in the automatic checks on GitHub, the container starts with one command and stays within a hard limit of 2 GB (`--memory=2g --memory-swap=2g`) while it calculates normal routes nonstop, three at a time (QR26). Record the routes per second: two generated loops per second (QR3) will need about 100. If memory runs out, solve it before anything else. Milestone 5 repeats this test with generated loops.

**Passed** on 26 December 2026: 41 routes per second with three clients and 46 with 100, no kill, 184 MB of its own memory plus 744 MB for the map file. One Claude and one Gemini reviewer checked the milestone. Their confirmed findings are fixed.

## 1. Curated loops on the map

- [x] 1.1 Formats, checks, and loading for loops and pass statuses, in a `content/` folder of this repository, from a configurable branch (FR31, FR32, FR33, QR13, C8, C10). Statuses here are test data only. Real ones come with 3.1. Evidence: tests with made-up files and Git repositories, and one real load from this repository on GitHub. `make check` checks the files, and the "container" job calculates every track. Not checked: that only a maintainer can publish. The author has to protect `main` on GitHub for that (QR13).
- [x] 1.2 Three loops, approved by the author on 26 December 2026, so not drafts: Sattelegg and Schwägalp; Albis, Ibergeregg and Schwägalp; Albis, Klausen and Sattelegg. Evidence: all three calculated on the real map: 151, 251, and 211 km without the way there. The first two also cross the small Ricken and Hemberg passes, because no other road connects their named passes sensibly. Not checked: riding them.
- [x] 1.3 Ride details, address search, and position on the map (FR1, FR26, FR38, FR49 [start location]). Evidence: interface tests, and the real app at 360 and 1280 px: address, tap on the map, and location button. The border was checked with 12 real places, including Büsingen and Campione. swisstopo's search knows no station names.
- [x] 1.4 Loops that fit the time window, including the ride there and back (FR3). Evidence: tests with fixed times. On the real map, 0.15 s from Zürich and 0.6 s from Geneva.
- [x] 1.5 Map, elevation profile, notices, credits, and source code link (FR24 [map and elevation], FR47, C3 [app], C10). Evidence: screenshots and axe in all four themes, and interface tests for a missing map, search, and profile. Only Chromium was checked, not Safari, Firefox, or a real phone.

**Gate:** a suitable loop appears from Zürich within 3 seconds, at phone and desktop size (QR2 [curated], FR37 [planning]). A draft loop stays hidden by default. With no approved loop, the app says that there are none yet.

**Passed** on 26 December 2026: two loops from Zürich main station within a second at 360 and 1280 px, drafts hidden, and a clear message without approved loops. One Claude and one Gemini reviewer checked the milestone. Their confirmed findings are fixed, among them a ride to a loop that crossed a closed pass.

## 2. Weather and ranking

- [x] 2.1 Forecast adapter with cache and limits (FR13, QR9, QR12, C7, C11). Evidence: tests with one recorded answer, broken answers, a hanging server, and the call limits, and real forecasts for three loops: 0.35 s at first, 0.17 s from the cache.
- [x] 2.2 Arrival windows (FR12). Evidence: tests with fixed times. Not checked: against recorded rides (QR1).
- [x] 2.3 Dry default, ranking, reasons, and weather along the route (FR14, FR15, FR24 [weather]). Evidence: tests, and the real app at 360 and 1280 px on a dry day, a wet day, and with a failed source (faked answer). axe found nothing.
- [x] 2.4 Best departure time (FR16), in steps of 30 minutes. Evidence: tests with fixed times.
- [x] 2.5 Warnings, and dates beyond the forecast (FR18, FR44, QR7, QR18). Evidence: tests, and the real app with ice in the real forecast and a date in February. Storms, strong gusts, and an old forecast were only seen with faked answers.

**Gate:** recorded weather with rain, ice, storms, and missing data gives the right ranking and warnings. One case has a pass road much higher than its forecast point, and still warns of ice.

**Passed** on 26 December 2026, in `test_weather_gate.py`. The recording has rain, ice, and missing hours. The storm is added, because it has none. One Claude and one Gemini reviewer checked the milestone. Their confirmed findings are fixed, among them missing weather shown as "No rain", and an ice warning missed on a warming morning. The fixes were tested, but not reviewed again.

## 3. Pass status and export

- [x] 3.1 Status from Git and FEDRO, never "open" when unclear (FR21, FR22, QR18). Evidence: tests with made-up messages, and the live feed: 55 closures, of which one was on a pass we know (Glaubenberg). Not checked: a feed with a reopened or withdrawn closure in real life, only made-up ones.
- [x] 3.2 Warnings that must be confirmed before export (QR19 [export]). Evidence: tests, and the real app by keyboard and mouse at 360 and 1280 px.
- [x] 3.3 GPX export with credits (FR25 [export], FR37 [export], QR4, C3 [GPX]). Evidence: tests, and a real file saved from the app. **Not checked: opening it in three navigation apps, as QR4 asks.** Someone has to do that on a phone.
- [x] 3.4 Rate limits and input checks (QR14 [all but GPX]). Evidence: tests. Not checked: behind a real proxy.
- [x] 3.5 Guide for hosts ([HOSTING.md](HOSTING.md)), and links to their legal and privacy notices (C4, C6, C9). Evidence: the "container" job runs the command from the guide. Not checked: the proxy settings, and whether the privacy notice is legally complete.

**Gate:** with every source switched off, no pass is shown as open and nothing crashes. **This is the first usable version**, once real pass statuses exist.

**Passed** on 26 December 2026, in `test_web.py` and in the real app with every source switched off. One Claude and one Gemini reviewer checked the milestone, and most of what they found was the same. Their confirmed findings are fixed, among them closures that disappeared when one part of a message was withdrawn, and rides along part of a closed road without a warning. The fixes were tested, but not reviewed again. The audit of the whole code before the first usable version found one duplicate, now merged. It didn't read the building of the map package again.

## 4. Editing and sharing

- [x] 4.1 Waypoints and GPX import (FR4, FR25 [import], FR49 [imported routes, and routes that leave Switzerland], QR14 [GPX]). Evidence: tests, and the real app at 360 and 1280 px. On the real map, five recorded rides are followed within 0.5 km of their length, and a ferry or a walk in a track is reported as missed. With each known pass closed in turn, 201 of 207 rides go around it. The other 6 cross the Bernina, which has no way around. Not checked: files from real devices.
- [x] 4.2 Meeting point from fuel stations (FR28, FR35). Evidence: tests, and real stations in the app.
- [x] 4.3 Share links, with warnings confirmed first (FR27, FR37 [sharing], FR45, QR19 [sharing]). Evidence: tests, and links and files opened again in the app. Not checked: the share menu of a phone, Safari, Firefox, and a screen reader.

**Gate:** a test proves that no shared link or file contains the start location.

**Passed** on 26 December 2026, in `test_meeting.py` (2,000 random rides, also from A to B) and `App.test.ts` (the finished link and file). One Claude and one Gemini reviewer checked the milestone. Their confirmed findings are fixed. The worst was that a ride from A to B could be shared with the rider's own start as its public end. The fixes were tested, but not reviewed again.

## 5. Generated round trips

- [x] 5.1 Choose passes and roads automatically (FR2). Evidence: tests, the load test in the container, and the real app at 360 and 1280 px. Not checked: whether the loops are nice to ride. Nobody has ridden one yet.

**Gate:** 18 test cases (6 towns, 3, 5, and 7 hours): at least 16 give a loop, none repeats more than 25% of its road, and 95% are ready within 10 seconds with 100 active users in the 2 GB container (QR2, QR3, QR26). The prototype reached 13 of 18, with up to 49% repeated.

**Passed** on 26 December 2026, on GitHub's machine: 18 of 18 with unknown passes and 16 of 18 without, at most 23% repeated. With 2 searches per second, 95% were ready within 3.9 and 3.8 seconds in two runs, counted from the start of the search, and at most 1.0 seconds for loops picked by hand. Before that, one version passed with 5.3 seconds and then failed with 10.3 on a slightly slower machine, so the search was made about 30% faster. No kill, with 298 MB of its own memory plus 761 MB for the map file. The two without a loop are 3 and 5 hours from Chur, where most ways out lead over a pass. One Claude and one Gemini reviewer checked the milestone, and Gemini also checked the fixes. Their confirmed findings are fixed. The last fixes, also those for speed, were tested, but not reviewed again.

## 6. Should

- [x] 6.1 A to B, and riding preferences (FR5, FR6, FR17). Evidence: tests with the real engine on a small made-up map, tests of the limits and the order, and the real app at 360 and 1280 px with live weather. On the Swiss map, only 4 of 400 trips between petrol stations and rest stops use unpaved roads away from their ends, because no other road leads there. Needs a new map package (`make map`). Not checked: whether the ways are nice to ride.
- [x] 6.2 Saving on the device, highlights, and offline use (FR29, FR30, FR46). Evidence: tests, and a real browser with the network off and the server stopped, which showed the ride with its route, map, forecast, age, and warnings. Tests cover the heights and the map of rides that were only opened. Offline use needs HTTPS. Not checked: Safari, Firefox, and a real phone.
- [x] 6.3 Fuel and rest stops (FR8, FR9, FR10). Evidence: tests of the plan with 300 random rides, of opening hours, and of the screens, and the real app at 360 and 1280 px with real stations. Needs the new map package (`make map`). Not checked: whether the stations really exist and are open.
- [x] 6.4 Updates at a stop (FR20, FR37 [trip updates], QR21). Evidence: the gate test with recorded weather, tests of which stops are left, and the real app at 360 and 1280 px with a set location, today's roads, and the live forecast. Not checked: a real phone on a real ride.
- [x] 6.5 Sunset, wet roads, roadworks, and departure from home (FR23, FR36 [done with 4.2], FR43). Evidence: tests with made-up messages and weather, three known sunset times, and the real app at 360 and 1280 px with the live feed and forecast. Not checked: whether a road that is called wet really is, and FEDRO's messages about jams and hazards on a ride.
- [x] 6.6 Rain radar (FR19, QR18 [radar]). Evidence: tests with made-up radar files, known places on the right pixel, and the real app at 360 and 1280 px, with live data on a dry day and with made-up rain. Not checked: real rain on the map.

**Gate:** a saved ride opens without a network. An update at a stop gives a drier alternative with recorded weather. Fuel stops keep the reserve in tests.

**Passed** on 26 December 2026. A saved ride opened in a real browser with the network off, with its map, heights, forecast, age, and warnings, also right after the first visit. A test with recorded weather gives a drier way at a stop. In 300 random rides, the plan keeps the reserve or warns. One Claude and one Gemini reviewer checked the milestone, and Gemini also checked the fixes. Their confirmed findings are fixed. The last five fixes were tested, but not reviewed again.

## 7. Public beta

- [x] 7.1 Several instances, recovery, and availability (QR8, QR10, QR22, QR23). Evidence: on GitHub, two instances run behind a proxy. After one is stopped without warning, all 25 following routes succeed on the other, and the same the other way round. A search that runs on the stopped instance fails and must be repeated. QR8 can only be measured after the launch. Recovery (QR10): on 26 December 2026, a fresh copy from GitHub was ready to plan after 3.5 minutes, with a map package built from new downloads. It ran without a container, and Python and Node packages were already on the machine. The image itself is built from nothing on GitHub at every push
- [ ] 7.2 Accuracy from 20 recorded rides, and tests with 5 new users (QR1, QR5). The script `backend/scripts/check_arrivals.py` compares recorded rides with the predicted window, on the machine where the rides are. The author does both after the beta is out, and corrects what is wrong (#45)
- [ ] 7.3 A dependable source for pass status. The beta can start without it (#1)
- [x] 7.4 A privacy notice inside the app, so that the author's own instance needs no `PRIVACY_NOTICE_URL` or `LEGAL_NOTICE_URL` (QR11, QR12, C6, C9). The author confirmed the text on 26 December 2026 (#44)
  - A page at `/privacy`, linked at the bottom. Structure and tone follow the author's notices at [fuet.ch](https://fuet.ch/privacy) and [arc.fuet.ch](https://arc.fuet.ch/privacy/): who is responsible, server logs, no cookies or tracking, data stored in the browser, who receives data, links, rights, changes, and the date of the last update.
  - The content is Dryline's own: everything listed under "Data protection" in [HOSTING.md](HOSTING.md), and what 6.2 saves on the device. "No third parties" from those notices would be wrong here, because the browser loads the map, address search, and heights from swisstopo.
  - The log section says the same as the other notices, because the author's proxy (Pangolin) logs all apps alike: IP address, time, page or file with the response code, browser, and referrer, deleted after 7 days. Dryline itself logs none of this (QR11), and the notice keeps the two apart. C9 advises hosts to keep IP addresses out of proxy logs. The author's instance differs from that on purpose, and the advice stays.
  - It also has the country check from the fuet.ch notice: the proxy looks up the country of the IP address on the server itself. It only lets requests from Switzerland through (#44).
  - `PRIVACY_NOTICE_URL` stays as an option that replaces the built-in notice. Other hosts must set it, because the built-in one names the author as responsible. HOSTING.md says so.
  - No legal notice for the author's instance: probably not required. [Art. 3 para. 1 lit. s UWG](https://www.fedlex.admin.ch/eli/cc/1988/223_223_223/de) covers offers in electronic commerce, and its other duties are about orders and contracts. Dryline is free and private, without ads, sales, or contracts. The law has no explicit exception for free offers, but the privacy notice already gives a name and an email address. Check again before taking money, donations, or ads. `LEGAL_NOTICE_URL` stays as an option for other hosts.
  - Evidence: tests that the page is served, and that a host's own notice replaces it. The page in the app at 360 and 1280 px, also in dark and high contrast.

**Gate for the beta:** a second instance takes over when the first stops, and a test restore takes under 4 hours. Without any settings, the app links to its own privacy notice, and the author has confirmed that its text is true. The author decides whether to publish.

**Passed** on 26 December 2026, on GitHub and in the real app. A Claude reviewer checked the whole code before the launch, and Gemini the milestone and the fixes. Their confirmed findings are fixed. The last five fixes were tested, but not reviewed again.

**After the beta is out** (author, 26 December 2026): QR1 and QR5 are met, pass statuses are renewed without gaps, and QR8 is measured. Until then, Dryline is called a beta.

## 8. Could and later

FR7, FR11, FR34, FR39, FR40, FR41, FR42, FR48, FR50, QR25. For the MCP endpoint, also C3 and C10.

## What only the author can provide

- Approval of any further loops, after riding or checking them
- A FEDRO token in `FEDRO_TOKEN`, for testing the live feed in 3.1
- Recorded rides for the riding times
- Permission from a source for pass statuses
- Hosting, domain, and the decision to publish, also for the map package and the container image

## Open problems

**Who renews the pass statuses?** (FR33, by the end of March 2027, [issue 1](https://github.com/gabrieltorresgamez/dryline/issues/1))

By hand, this means checking every open pass weekly in spring and autumn, and monthly in summer. Until it is solved, passes without a current status are left out, also those that stay open in winter, such as Sattelegg. Since rides also cross low passes such as Ricken and Hirzel, those need a current status too, or their loops are left out. Building can start without it. Ideas, none of them decided:

- Get permission from IG Alpenpässe or the cantons to use their status. This solves it best.
- Prepare one pull request a week that lists the statuses about to expire, with links to the official pages, so the author only checks and approves.
- Let low passes that rarely close have a longer expiry. This changes FR33, so it needs the author's OK.

**Small limits of the forecast** (FR18, C11)

- When cold air lies in a valley, it can be colder there than the usual change with height suggests. An ice warning in the valley could then be missed.
- Every new place on a ride needs a forecast call. One search with generated loops needs about 30 to 70 new ones, and all searches of an hour together about 1,000 to 1,500. Each forecast is used for two hours, so a day full of searches needs about 6,000 to 9,000 of the 9,000 calls (estimated, not measured). One hour gets at most a sixth of them, so someone who asks for forecasts everywhere can empty one hour, but needs six to empty the day. The app then says that the forecast is missing. If that happens often, see the question in #46.
- Two instances with the same FEDRO token fetch the whole list twice a day, and FEDRO wants once at most. The guide tells hosts to ask FEDRO first.
- The daily count of forecast calls starts again at zero after a restart. Many restarts in one day could pass Open-Meteo's limit.

**Small limits of generated loops** (FR2)

- Some starts in the mountains get no loop, such as Zermatt or Samnaun, because there is only one road out.
- Unpaved roads are avoided as far as the map knows them. A ride can still use one if there is no other way, and the app doesn't say so.
- The road surface and driving bans at weekends or for noise aren't known. A loop can use the Pragel, which has a weekend ban, but only if the rider allows unknown roads, and with a warning.
- Above a tunnel, the height model gives the mountain. This causes needless warnings about unknown high roads, for example in the Gotschna tunnel between Davos and Klosters, and loops avoid that road unless the rider allows unknown ones. The weather also uses the wrong height there. To solve it, the map package has to say where tunnels are.
- The load test uses a day beyond the forecast and no closed roads, so the calls to other services aren't part of it.

**Small limits of the closed roads** (FR21)

- FEDRO names only some places along a closed road. A ride that uses the road between two of them, and comes near neither, isn't warned. Roadworks beside it aren't shown either.
- Winter barriers can be several kilometres below the top. If FEDRO names only the barrier, the pass itself isn't marked as closed, but a ride along that road gets a warning.

## Decision log

| Date | Decision | Why |
|---|---|---|
| 2026-12-26 | Curated loops before generated ones | Useful sooner, and generated loops aren't reliable yet |
| 2026-12-26 | Models may push branches and open pull requests, but never merge | The author stays in control, and the 2 GB test needs GitHub |
| 2026-12-26 | Limits for pass status, ice, and rain agreed (FR33, FR18, FR15) | Renewing the statuses still needs a solution, see Open problems |
| 2026-12-26 | One GitHub issue per plan item, closed by the pull request | The author can follow and comment without reading code |
| 2026-12-26 | A small swisstopo height model in the map package | Without it, ice warnings on passes can be wrong |
| 2026-12-26 | The three loops in 1.2 are approved | The author approved the choice of passes. The exact waypoints come with 1.2; other passes or a clearly different route need a new approval |
| 2026-12-26 | Sharing and waypoint editing after the first usable version | Friends can already use the exported GPX |
| 2026-12-26 | No ferries or car trains in routes | They need a ticket and a timetable, and the engine doesn't say when it uses a car train. A setting can follow with FR6 |
| 2026-12-26 | A stop more than 2 km from a road is refused | The engine would silently move it, by up to 35 km |
| 2026-12-26 | A newer map package isn't loaded by itself: delete `map` in the data folder and restart | C13 asks for regular builds, not for automatic updates. The guide for hosts (3.5) will explain it |
| 2026-12-26 | Logs hide the text of errors and of messages from unchecked libraries | Such texts can contain locations (QR11). Error types and code lines stay |
| 2026-12-26 | TypeScript 6 instead of 7 | The Svelte checker supports 7 only as an experiment |
| 2026-12-26 | Loops and passes are TOML files. A "closed" status has no expiry date | Easy to read and edit by hand. FR33 says that "closed" stays until it is changed |
| 2026-12-26 | The 30 days for "open" apply only if the whole time is within June to September | The stricter reading of FR33, because snow can come in October |
| 2026-12-26 | Loops name only the passes in their title. Ricken and Hemberg are in the description or on the map | They are low links between the approved passes |
| 2026-12-26 | Default breaks: 15 minutes for every full 1 h 30 min of riding | FR1 asks for a default. The app shows it, and the rider can change it |
| 2026-12-26 | Until 3.1, loops over passes with an unknown status are shown with a warning | There are no statuses yet, so leaving them out (FR22) would hide every loop. 3.1 adds the rule together with real statuses |
| 2026-12-26 | The way from the start joins a loop at whichever of the three nearest waypoints is quickest | Simple and fast. The whole loop is still ridden. Changed with 5.1, see below |
| 2026-12-26 | The start can't be a station name | swisstopo's search has none, and another search service would see rider data. Addresses, places, and passes work |
| 2026-12-26 | Closed passes also count on the way to a loop and home, and passes there are named in the warning | A review found a ride over a closed Ibergeregg. Only passes in `content/` can be recognised, and the app says so |
| 2026-12-26 | The Schwägalp point is the top of the road (1299 m), not the cable car station (1351 m) | The station is on a side road, so rides over the pass weren't recognised |
| 2026-12-26 | The map sets the start only while the entries are open | Otherwise one accidental tap throws the loops away |
| 2026-12-26 | Arrival windows are 15% of the time since departure each way, at most 45 minutes, with breaks spread evenly | The widest that QR1 allows, so that rain is rather found than missed. Recorded rides can narrow it |
| 2026-12-26 | Strong gusts start at 60 km/h | The spec leaves it open. Riders can change it with FR17 |
| 2026-12-26 | Order: dry, then unknown, then wet. Within each, fewer gaps in the forecast, then fewer hazards, then less rain, then the longest ride | A missing forecast may not count as dry, but it isn't known rain either. SPEC.md leaves the weighing within the limits open |
| 2026-12-26 | Ricken and Hemberg are fine in the loops. Newly found passes may be added without asking if they are real, their point is on the road, and motorcycles can ride them | The author said so in the working session |
| 2026-12-26 | 30 passes added, found by calculating the ways to our loops from 42 places | Each is a "Strassenpass" or "Pass" at swisstopo and lies within 5 m of a road that the engine uses for motorcycles. Hemberg isn't added, because swisstopo lists it only as a village. Bans for certain days or noise weren't checked |
| 2026-12-26 | Each hour gets the colder of the temperatures at its start and its end | Open-Meteo gives temperatures for the full hour. A review showed a missed ice warning on a warming morning |
| 2026-12-26 | If the time to leave has passed, the ride starts now | Otherwise the app suggested a departure in the past |
| 2026-12-26 | Departure times that reach past the end of the forecast are only suggested if there is no other | Otherwise the app avoided known rain by leaving into hours that nobody knows (FR44) |
| 2026-12-26 | From 3.1, loops over passes with an unknown status are left out until the rider asks for them (FR22) | Replaces the rule "Until 3.1" above. As long as there are no real statuses, this affects every loop |
| 2026-12-26 | A closure within 700 m of the point of a pass closes the pass. A ride is blocked if two neighbouring places of a closure are within 150 m of it | A closure is given as places along a road, often some distance from the top. Two places in a row show that the ride uses that road and doesn't only cross it |
| 2026-12-26 | Two neighbouring places only block a ride if it gets from one to the other without a long way around, at most five times the straight line plus 1 km | Otherwise a ride that touches both ends of a closed road on other roads was left out |
| 2026-12-26 | Changes from FEDRO are merged part by part, and closures that aren't surely for other vehicles or single lanes count | A closure too many is safer than one too few. Everything is loaded again once a day |
| 2026-12-26 | Any other closure with a place within 700 m of the ride is a warning, and so are closures at a single place or at certain times. On a pass, closures at certain times close it | The feed doesn't say clearly enough whether the ride is affected, and a pass has no way around |
| 2026-12-26 | The table that turns FEDRO's place codes into positions is downloaded at start, not kept in the repository | FEDRO's terms forbid passing on its data |
| 2026-12-26 | The GPX file is made in the browser, with points left out if they are less than 3 m off the line | The server never learns what is saved, and older devices stop at 10,000 points |
| 2026-12-26 | The GPX file credits OpenStreetMap and the loops, not swisstopo, FEDRO, or the forecast | Only roads and loops are in the file |
| 2026-12-26 | One confirmation covers all warnings of a ride, also a missing or old forecast | QR19 asks for a confirmation. Several in a row would only be clicked away |
| 2026-12-26 | 60 searches per minute and address, and at most 20 kB per request. Hosts can change the first | The spec leaves it open. A rider needs a few, and friends can share one address |
| 2026-12-26 | Roads abroad are left out when the map package is built, except within 100 m of the border | Otherwise a ride could go through France (FR49). It costs 2.4 km of main roads inside Switzerland, at the crossings |
| 2026-12-26 | An own ride goes around closed passes and roads by itself. If its stops leave no way around, it is shown with a warning that has to be confirmed | FR21 asks to avoid closures, but the rider chose these stops |
| 2026-12-26 | An opened GPX file is followed with up to 50 waypoints, and the app says how much of it is missed | So the rider can change it like any other ride, and it gets times, weather, and warnings. A track itself can't be edited |
| 2026-12-26 | Without a start, an opened file starts and ends where the file does. With one, the way there and back is added | FR25 wants both |
| 2026-12-26 | Shared rides leave out the rider's own stops before the meeting point, on the last part home, and within 2 km of the start. Stops of a published loop stay | The rider's own stops can show where they live, even without the start itself (FR35) |
| 2026-12-26 | The name of an opened file isn't shared. The rider can enter one | It can be something like "From home to work" |
| 2026-12-26 | The meeting time is the suggested departure plus the way there, rounded up to 5 minutes | FR36 comes with it, because the way there is known anyway |
| 2026-12-26 | The ride in a link is after the "#", with a version and a checksum | Browsers don't send that part, so it is in no log. Opening the link sends the shared stops to calculate the ride |
| 2026-12-26 | To go around a closed pass, the engine leaves out the road that the ride uses there, up to 6 times in a row | An old road can run beside the main one, and one way around can lead to the next closed pass |
| 2026-12-26 | The first and last point of an opened file are private like the own start | The file may have been recorded from home |
| 2026-12-26 | Generated loops choose from the known passes and one fuel station in each square of 8 km | Passes alone gave 16 of 30 test rides a loop. Fuel stations are on real roads everywhere, and are already in the map package |
| 2026-12-26 | The generator guesses 1,500 loops from straight lines, calculates only the best 10 to 30, and learns the pace and the shared roads from each. | Few calculations keep it fast enough for two searches per second |
| 2026-12-26 | Repeated road counts from 1 km before or after | Otherwise the bends of a pass road would count as ridden twice |
| 2026-12-26 | Generated loops have their own request and join the list later, sorted by weather together with the others | Loops picked by hand still appear within 3 seconds (QR2) |
| 2026-12-26 | At most two loops are generated at once, and one thread stays free | Everything else keeps answering quickly |
| 2026-12-26 | Generated loops aren't drafts, but say that nobody has checked their roads by hand. Their stops count as private when sharing | They depend on the rider's start, so nobody can approve them, and the stops could show where the rider lives |
| 2026-12-26 | 23 more passes added, all above 1,000 m, by the same rules as before | Generated loops can go anywhere, and a pass that isn't in the list can't be recognised as closed. Left out: roads that only lead abroad (such as Splügen, Umbrail, Gr. St-Bernard), and those with bans, gravel, or a dead end (such as Pragel, Grosse Scheidegg, Sanetsch) |
| 2026-12-26 | A high point of the road counts as unknown if it is above 1,400 m, at least 200 m above the lowest road before and after (50 m if the ride starts or ends high up), and more than 2 km from a known pass. Generated loops avoid it like an unknown pass, and every ride shows a warning that must be confirmed | A review found loops over high roads that aren't in the list. They can be closed or icy, and nobody would have said so |
| 2026-12-26 | Around a closed or unknown pass, a generated loop gets extra stops | Only the stops are kept when a ride is shared or changed. Without them, the ride could go back over the pass |
| 2026-12-26 | At most 20 searches for generated loops may wait. More get a message to try again, and abandoned ones are skipped | Otherwise everybody waits longer and longer, also for searches that nobody needs any more |
| 2026-12-26 | While other riders wait, the generator takes the first good loop instead of the best few, and tries loops that lead around closed or unknown passes last | Both cost the most time. This way nobody waits long at busy times. Calculating only parts of a loop, a cache shared between searches, and a third search at once were tried and didn't help |
| 2026-12-26 | The way from the start joins a loop at the nearest waypoint, and the next two are only tried if that way doesn't fit or isn't known to be open | Saves almost half the routes. In 60 random searches the same loops fit, and their rides got about 5 minutes longer on average |
| 2026-12-26 | The map package marks unpaved roads with the bridge tag, and only them, and the engine leaves out bridges. An older package is refused | The engine can't leave out unpaved roads for motorcycles, and nothing else uses that tag. Asking it for the unpaved parts of each way took too long, and it calls main roads with a mountain bike tag unpaved, such as the Glaubenberg |
| 2026-12-26 | Fuel stations and rest stops in a motorway rest area are only used if the rider wants motorways. The map package marks those within 400 m of a rest area beside a motorway | About 70 stations and half of the rest areas can't be reached from other roads, even if the ride passes right beside |
| 2026-12-26 | A fuel station with unknown opening hours can be recommended, and is labelled so. One that is closed at that time is not | Only 3 in 10 stations have opening hours. Leaving out the others would warn about gaps that don't exist |
| 2026-12-26 | The range of the bike is remembered, but not how much was left in the tank | FR29. An old value would be wrong the next time |
| 2026-12-26 | The server fetches the radar image from MeteoSwiss every 5 minutes, and sends it to the app only when the rider turns it on. After 60 minutes it isn't shown any more | QR12: MeteoSwiss doesn't see the rider's address. An old image would say nothing about now |
| 2026-12-26 | A road may be wet for 3 hours after rain, for 12 hours below 10 °C, and for 24 hours after snow. These are our estimates. The warning doesn't change the order of the rides | FR43 only asks for a warning. No source tells whether a road is wet |
| 2026-12-26 | Roadworks, jams, and hazards from FEDRO are named with their place, but don't need to be confirmed. A jam or hazard without an end counts for one day | The road stays open, and motorways nearly always have some. FEDRO's points are up to 621 m off the road, and those more than 150 m away aren't shown, so the app says that there can be more |
| 2026-12-26 | Generated loops are calculated in two helper processes of the app, each with its own routing engine. The map file stays shared | GitHub's machines differ by half in speed, and the slower ones didn't reach two searches per second, also with the version of milestone 5. Python runs one thread at a time, so a third search at once didn't help. Measured here on four cores: 9.3 searches per second instead of 6.3, for about 200 MB more memory |
| 2026-12-26 | An update at a stop shows the rest of the ride leaving now. Only if it has a warning or doesn't meet the weather limits, the app also looks for a better time to go on, the direct way, and other ways that take about as long | FR20 asks for an alternative "if needed" |
| 2026-12-26 | Which stops are left follows from the closest part of the ride. Where a road is ridden twice, the time decides | Riders don't have to tick off stops. "Whole ride" goes back if it guessed wrong |
| 2026-12-26 | By default: as many curves as possible, no motorways, no unpaved roads, but toll roads | In Switzerland, nearly all toll roads are roads that need the motorway sticker, which most riders have. Some main roads need it too |
| 2026-12-26 | A ride from A to B gets the direct way and up to two others that use 85 to 100% of the riding time | The engine alone skips the best roads. The same search as for round trips makes them |
| 2026-12-26 | Rain up to the rider's own limit is called "within your limits", never "dry". Limits for cold and gusts are off by default, and the warnings stay on whatever the limits are | FR15 and QR18 |
| 2026-12-26 | "Best roads first" sorts rides within the limits by passes and bends. Rides over a limit are always sorted by weather | FR15 asks for the driest ones if no ride meets the limits |
| 2026-12-26 | Links to shared rides also carry the choice of roads, as version 2. Weather limits aren't shared | Without the roads, others would get another way. The app isn't published yet, so no links of version 1 are in use |
| 2026-12-26 | The search shows towns before municipalities, whose point is the middle of their area | For Chur, that point is on a mountain, 850 m above the town |
| 2026-12-26 | The privacy notice becomes part of the app (7.4) | The author wants an instance that needs no settings for it |
| 2026-12-26 | The author's proxy logs IP addresses for 7 days, also for Dryline, and the privacy notice says so | The proxy is set up once for all of the author's apps |
| 2026-12-26 | Saved rides and settings are kept in the browser's simple storage, and the map along them in its cache. No account, no copy on the server | FR26, FR29, QR11. There is room for about 50 rides |
| 2026-12-26 | A saved ride keeps its map down to a zoom level at which villages can be read, about 14 to 18 MB | One level more would be three times as much. Offline, the map doesn't zoom in further |
| 2026-12-26 | The last five rides opened from a link or file are kept too, until newer ones replace them | FR46 asks for opened rides without a network. Their map is kept as well, about 14 MB each |
| 2026-12-26 | At the start, the app asks for the outlook of up to 10 favourites on the next 5 days. A day is only suggested if the weather is within the limits and nothing on the way is closed | FR30. Ice, storms, gusts, and unknown passes are named beside the day |
| 2026-12-26 | On days that can be a public holiday, opening hours are shown as unknown, unless a station is always open | Holidays differ by canton, and "open" would be a guess (QR18) |
| 2026-12-26 | A saved pass status that was "open" becomes unknown once it is out of date, also without a network | QR18. The app gets the end date with each status |
| 2026-12-26 | A motorway service area is only shown if it can be reached from the rider's side of the road | Leaving and coming back would otherwise cost many kilometres |
| 2026-12-26 | Favourites that came from a link get no outlook for the next days | Their start and times belong to a group, so another day would be wrong. They still open with the current forecast |
| 2026-12-26 | A saved ride isn't suggested for today if too little of the day is left | FR30. The weather alone would say yes |
| 2026-12-26 | Arrivals are compared at each quarter of a recorded ride, with automatic breaks. A ride counts only if Dryline can follow at least 90% of it | QR1. One ride then gives four arrivals, and rides on other roads would say nothing about the times |
| 2026-12-26 | Several instances share the map package, but each has its own data folder. The guide shows Caddy, which the automatic check also uses | QR22, C7, C13. Any proxy with health checks works |
| 2026-12-26 | Four requests of one address run at once, and more wait instead of being refused | The audit before the launch found that one address could keep all threads busy. Many riders on mobile networks share an address, so refusing would hit the wrong ones |
| 2026-12-26 | A forecast is used for two hours instead of one, and one hour gets a sixth of the daily calls | The models change every 3 to 6 hours, and a forecast only counts as old after 3 (QR18). A limit per address over hours would need the address in memory for longer than the privacy notice says (QR11) |
| 2026-12-26 | Browsers keep only files whose name changes with their content, and each rider stays on one instance. A new version of the app takes over once all its pages are closed | After an update, an old page looked for files that no longer exist, and stayed blank |
| 2026-12-26 | The author's instance only answers requests from Switzerland, and the privacy notice says so | Decided by the author (#44) |
| 2026-12-26 | The public launch starts as a beta. Recorded rides, test users, and the source for pass statuses come after it | Decided by the author (#1, #45). Until then, passes without a current status are shown as unknown, never as open |
