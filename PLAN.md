# Dryline: build plan

What is still open, and why things are as they are. Priorities stay as in [SPEC.md](SPEC.md). How to work is in [AGENTS.md](AGENTS.md).

**Start given:** yes, by the author in the working session on 26 December 2026, for milestones 0 to 7.

**Now:** milestones 0 to 7 are built and merged, apart from what comes after the beta. All Must and Should features exist. The author puts the beta online.

Numbers such as 3.1 mean items of finished milestones. Their text and evidence are in the Git history of this file (last complete version: `git show a5d3c7e23ee7:PLAN.md`) and in the pull requests.

C1, C2, and C12 (free, cheap to run, English only) apply to every item.

## 7. After the beta is out

- [ ] 7.2 Accuracy from 20 recorded rides, and tests with 5 new users (QR1, QR5). The script `backend/scripts/check_arrivals.py` compares recorded rides with the predicted window, on the machine where the rides are. The author does both, and what is wrong gets corrected (#45)
- [ ] 7.3 A dependable source for pass status, by the end of March 2027 (FR33, #1)
- [ ] 7.5 Measure how reliably the author's instance runs (QR8)

**Gate:** QR1 and QR5 are met, pass statuses are renewed without gaps, and QR8 is measured. Until then, Dryline is called a beta.

## 8. Ideas

The author chooses which one is built, and when. The first two are small and recommended.

- [ ] 8.1 The right height in tunnels, see "Small limits of generated loops" (FR13, FR18)
- [ ] 8.2 Open a ride in Google Maps (FR50)
- [ ] 8.3 A guide for people who want to propose loops (FR34)
- [ ] 8.4 Use through a chatbot, by MCP (FR39, FR40, QR25, C3, C10)
- [ ] 8.5 Multi-day tours (FR7). Wait until riders ask
- [ ] 8.6 Routes up to 50 km abroad (FR48). Wait until riders ask

## What only the author can provide

- Approval of any further loops, after riding or checking them
- Recorded rides and test users (7.2)
- Permission from a source for pass statuses (7.3)
- Protection of `main` on GitHub, so that only maintainers can publish loops and pass statuses (QR13)
- Hosting, domain, and the decision to publish, also for the map package and the container image

## Never checked

- A real phone, Safari, Firefox, and a screen reader
- A saved GPX file in three navigation apps (QR4), and files from real devices
- Whether the loops and other ways are nice to ride, and whether the fuel stations exist and are open
- The author's own proxy
- FEDRO messages about reopened or withdrawn closures, jams, and hazards on a real ride. Only made-up ones were tested
- Real rain on the radar map, and whether a road that is called wet really is

## Open problems

**Who renews the pass statuses?** (FR33, by the end of March 2027, [issue 1](https://github.com/gabrieltorresgamez/dryline/issues/1))

By hand, this means checking every open pass weekly in spring and autumn, and monthly in summer. Until it is solved, passes without a current status are left out, also those that stay open in winter, such as Sattelegg. Since rides also cross low passes such as Ricken and Hirzel, those need a current status too, or their loops are left out. Ideas, none of them decided:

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
| 2026-12-26 | Fuel prices and the chatbot's own maps and views were dropped (FR11, FR41, FR42). MCP stays an idea | Decided by the author. No open Swiss source for fuel prices was found |
| 2026-12-26 | Finished milestones are removed from this file | Git and the pull requests keep them, and the open work is easier to see |
