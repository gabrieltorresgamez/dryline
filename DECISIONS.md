# Dryline: decisions and known limits

Why things are as they are, and what doesn't work well yet. What Dryline must do is in [SPEC.md](SPEC.md). What is still to do is in the [issues](https://github.com/gabrieltorresgamez/dryline/issues).

Milestones 0 to 7 are built, and all Must and Should features exist. Dryline is called a beta until QR1 and QR5 are met, pass statuses are renewed without gaps, and QR8 is measured (#40, #41, #54).

Numbers such as 3.1 mean items of these milestones. Their text and evidence are in the Git history (`git show a5d3c7e23ee7:PLAN.md`) and in the pull requests.

## Known limits

### Pass status (FR33)

- Until #1 is solved, rides over passes without a current status are left out unless the rider asks for them. This also affects passes that stay open in winter, such as Sattelegg, and low ones such as Ricken and Hirzel.
- The author has to protect `main` on GitHub, so that only maintainers can publish loops and pass statuses (QR13).

### The forecast (FR18, C11)

- When cold air lies in a valley, it can be colder there than the usual change with height suggests. An ice warning in the valley could then be missed.
- Every new place on a ride needs a forecast call. The first search with generated loops needs 60 to 260 new ones, 140 on average, and `Show 5 more` up to 150, 50 on average (18 rides from 6 towns, for 3, 5, and 7 hours, when nothing was fetched yet). Searches share them: these 36 needed 1,265 together. At most 540 can be fetched in a minute, so after about three first searches in different regions within one minute, the next one gets rides without a forecast. All searches of an hour together need about 1,000 to 1,500. Each forecast is used for two hours, so a day full of searches needs about 6,000 to 9,000 of the 9,000 calls (estimated, not measured). One hour gets at most a sixth of them, so someone who asks for forecasts everywhere can empty one hour, but needs six to empty the day. The app then says that the forecast is missing. If that happens often, see #46.
- Two instances with the same FEDRO token fetch the whole list twice a day, and FEDRO wants once at most. The guide tells hosts to ask FEDRO first.
- The daily count of forecast calls starts again at zero after a restart. Many restarts in one day could pass Open-Meteo's limit.
- Mountains more than 10 km away in another country can be missing in the heights. Close to the border, a low sun may then be shown although such a mountain hides it.
- In the hour of sunrise or sunset, a clear sky can show as "some sun", because the forecast gives the sunshine of the whole hour.

- On the rain map, the forecast jumps from hour to hour, and showers can be in the wrong place. It can also differ from the chart, which shows the range over the whole arrival window, from Open-Meteo (FR54).

### Generated loops (FR2)

- 18 of 21 rides (7 towns, for 3, 5, and 6 hours, only over passes known to be open) get 5 loops in the first answer. The other three start in Chur and get none, because every loop there needs a pass that nobody has checked. While other riders wait, a search gets fewer: with one waiting about 3 to 5, with ten waiting about 2. `Show 5 more` finds between 0 and 20 or more further ones.
- "Clearly different" means that a loop shares less than half of its road with each other one in the list. Close to the start, many loops share the same roads.
- Loops without a pass are named after places on the way only with a map package from 27 December 2026 or later. With an older one, they are named after their direction.
- Some starts in the mountains get no loop, such as Zermatt or Samnaun, because there is only one road out.
- Unpaved roads are avoided as far as the map knows them. A ride can still use one if there is no other way, and the app doesn't say so.
- The road surface and driving bans at weekends or for noise aren't known. A loop can use the Pragel, which has a weekend ban, but only if the rider allows unknown roads, and with a warning.
- In a tunnel, the height is an even slope between its two ends, whose heights can be up to about 70 m off, like those of other roads. The elevation profile still shows the mountain above, because it comes from swisstopo. A stop placed inside a tunnel also gets the height of the mountain, which can cause a needless warning. This can happen with an opened GPX file. Galleries and other roofs over the road keep the height of the ground.
- The load test uses a day beyond the forecast and no closed roads, so the calls to other services aren't part of it. The automatic checks run it for 30 seconds and allow 1.5 times the limits of QR2, so they only notice a clearly slower app. For QR2 and QR3 themselves, run `load_loops.py` without options.

### Google Maps (FR50)

- Google Maps takes at most nine places between the start and the end. In a test on nine rides with our own router in place of Google's, all passes stayed on the way, but only 53 to 76% of the roads. In a phone's browser without the app, Google only takes three places (from its documentation, not tried).

### Chatbots (FR39)

- Dryline can't make sure that a chatbot passes on the warnings, or asks before it confirms them. The page behind a link shows them again, and asks before a GPX file is saved (QR19).
- A chatbot turns place names into positions itself, and can be wrong by some hundred metres or more.
- Someone who knows the address can use up the hourly limit, and chatbots then have to wait. The app itself isn't affected.

### The closed roads (FR21)

- FEDRO names only some places along a closed road. A ride that uses the road between two of them, and comes near neither, isn't warned. Roadworks beside it aren't shown either.
- Winter barriers can be several kilometres below the top. If FEDRO names only the barrier, the pass itself isn't marked as closed, but a ride along that road gets a warning.

## Never checked

- A real phone, Safari, Firefox on a phone, and a screen reader. In Firefox on a computer, only choosing a place and the way to a ride on the map were tried
- A saved GPX file in three navigation apps (QR4), and files from real devices
- Whether the loops and other ways are nice to ride, and whether the fuel stations exist and are open
- The author's own proxy
- FEDRO messages about reopened or withdrawn closures, jams, and hazards on a real ride. Only made-up ones were tested
- Real rain on the radar map, and whether a road that is called wet really is

## Decision log

| Date | Decision | Why |
|---|---|---|
| 2026-12-26 | Curated loops before generated ones | Useful sooner, and generated loops aren't reliable yet |
| 2026-12-26 | Models may push branches and open pull requests, but never merge | The author stays in control, and the 2 GB test needs GitHub |
| 2026-12-26 | Limits for pass status, ice, and rain agreed (FR33, FR18, FR15) | Renewing the statuses still needs a solution, see #1 |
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
| 2026-12-26 | Open work lives only in issues, and PLAN.md became this file. An issue starts no work: the author says in the working session which one is built | Decided by the author. Two lists would soon disagree |
| 2026-12-26 | The map package holds a height for each point inside a tunnel, and the app looks up exactly these points. An older package is refused | A road that crosses above has other points, so it keeps its own height and its warnings. The routing engine doesn't say which parts of a way are tunnels (#48) |
| 2026-12-26 | Google Maps gets the passes of a ride first, then the places farthest off the way so far | Places chosen by shape alone lost up to three of five passes, and the loop's own waypoints kept fewer of the same roads (#49, FR50) |
| 2026-12-26 | The entrance for chatbots asks the web API inside the same process | Planning, input checks, and messages can't differ from the app (FR40, QR25). Only the words for the weather and the warnings exist twice, and shared test cases keep them the same (#51) |
| 2026-12-26 | Chatbots get a link instead of a GPX file. If the ride has warnings, there is no link until they are named as confirmed | A file would be too long for a chatbot, and the page behind the link can save it (FR39 asks for one of the two). The confirmation follows QR19 |
| 2026-12-26 | One setting turns chatbots on and limits them for each hour, and one question is answered at a time | A search can need 70 forecast calls, so a limit per minute would still use up the daily share. One at a time leaves the other threads to the app (QR25) |
| 2026-12-26 | On a phone, the form, the list, and a ride fill the screen, and the map with the chart opens on top when the rider asks for it. The sheet with three sizes was dropped | Decided by the author. With the keyboard open, the map left no room for the fields (#82, QR17, QR21). The map is only loaded once it is opened, and the phone's own way back closes it |
| 2026-12-26 | The notice that Dryline is a planning aid is one line at the end of the panel. Its full text and all sources open from there. A ride names the time of its forecast, with a link to Open-Meteo, and of its closures | Decided by the author, to leave more room for the rides (#82, FR47, C3). Open-Meteo asks for a link beside its data. Old or missing data still gets a warning (QR18) |
| 2026-12-26 | A card in the list names three warnings, those that can end a ride first, and says how many more there are | The ride itself and the question before saving name all of them (#82, FR18, FR22, QR19) |
| 2026-12-26 | Above the chart, the same cells show the whole ride or one place, and an unknown value says so. In the numbers, the row of that place has the orange line of the chosen ride | Nothing moves while the rider looks along the way (#81, FR24, QR18). The row stands for a place on the orange route |
| 2026-12-26 | With gaps in the forecast, the rain above the chart reads "0.4 mm/h + gaps", without "up to" | A missing hour can have more rain, so "up to" would promise too much (QR18) |
| 2026-12-26 | Where a grey ride shares a road with the chosen one, a tap means the chosen one | Otherwise riders couldn't read the weather there (#80, FR24) |
| 2026-12-26 | Where a ride uses the same road twice, pointing at it on the map shows the first time | The text names the time, so it is clear which one is meant. The chart reaches both (#61, FR24) |
| 2026-12-26 | Very small or strongly zoomed windows scroll as one page | A fixed layout would leave only a few lines there (QR6) |
| 2026-12-26 | Dryline launches with the free forecasts of Open-Meteo, and we watch how often they run out | It should be enough for a day full of searches, and a missing forecast is never shown as dry. Fetching the data directly from MeteoSwiss is the next step if it isn't (#46) |
| 2026-12-26 | The chart shows rain as a range, "0.0–1.2 mm/h", and calls it dependent on place and time, not "possible" | It is how much one forecast changes over the arrival window and along that part of the ride, not how sure the forecast is. The highest value still decides the order, the limits, and the warnings (#70, FR15). Without all hours, no lowest value is shown (QR18) |
| 2026-12-26 | A place without rain gets a mark in the chart from a 30% chance of rain | Decided by the author. Every chance above 0% would mark about half of all dry places. The text and the numbers show every chance (#70, FR15) |
| 2026-12-26 | The wind of a part is the strongest mean in the arrival window, with its direction at that time. It is only shown and never decides anything | The warnings and limits already use the gusts, which are stronger (FR18, #63). If a value is missing, the wind is unknown, and the ride can still count as dry, because wind says nothing about rain (QR18) |
| 2026-12-26 | Mountain shadows are calculated with one height every 200 m, plus half a degree | Compared with swisstopo's fine heights at 23 places in deep valleys, sun or shadow was right at 98% of the times. The first and last sun were within 20 minutes on 94% of the days each, and both on the same day on 89%. `check_shadows.py` repeats it (#64) |
| 2026-12-26 | Between rides with equal weather, the sunnier one comes first, before the longer one. The sun counts for nothing if it is unknown or old, if any rain or a chance of 30% or more is forecast, or if the road may be wet | Decided by the author: the sun only chooses between equal rides. Rain, gaps, and dangers always come first (#64, FR51, FR15, FR18, QR18) |
| 2026-12-26 | The sun doesn't change the suggested departure | It should only choose between rides (#64). Leaving later for the sun could also mean riding home in the dark |
| 2026-12-26 | Only the forecast's sunshine duration is used, not its direct radiation | The duration already counts only sun that is strong enough to feel, and it needs no limit of our own (#64) |
| 2026-12-26 | Where heights are missing within 10 km, such as close to the border, it stays unknown whether the sun shines | A mountain abroad could hide it (QR18). About 4% of the fuel stations and rest areas are affected |
| 2026-12-26 | 32 more Swiss passes added from Wikipedia's list of Swiss road passes (90 total), including 5 paved main or cantonal road passes that swisstopo labels as a place rather than a pass (Mutschellen, Orn, Sattel, St. Anton, Wissegg). Kerenzerberg stays out | Decided by the author: keep Wikipedia passes that motorcycles can ride inside Switzerland. Each lies within 5 m of a paved motorcycle road in Valhalla and connects through inside Switzerland. Kerenzerberg is only a `Gebiet` at swisstopo, and treating Hauptstrasse 3 along Lake Walen as an unknown pass leaves Chur with no non-motorway loop when unknown passes are left out. Border-only crossings, dead ends, gravel-only roads, and roads with bans or permits also stay out (FR21, FR22, FR49) |
| 2026-12-26 | A simple view with fewer options, which new users get first (FR52) | Decided by the author, also how the options are split (#92). Fewer controls, never fewer warnings |
| 2026-12-26 | Mountain shadows on the map follow the place that the rider points at, at the estimated arrival there. Otherwise they show the current time. Only the full view offers them (FR53) | Decided by the author (#66). What counts is the shadow when the rider gets there. This replaces the time slider that was proposed |
| 2026-12-26 | The proposed meeting points are the three fuel stations nearest to the start in a straight line, in any direction and at any distance. Those within 100 m are left out, because the app refuses them | Decided by the author: stations along the ride were often 15 to 30 km away. Closer than 2 km, the app still warns that others can guess where the rider lives, and doesn't choose the station by itself if it is the first (FR28) |
| 2026-12-26 | Only the loop over Albis and Buchenegg stays. The three loops from 1.2 are removed, their passes stay | Decided by the author, who added only this one by hand. Generated loops cover the rest |
| 2026-12-26 | If the meeting point is on the way home, after all other stops, the group rides the whole loop. Only the rider's own stops at its beginning and end that are closer to the start than the meeting point are left out, and any within 2 km | Otherwise all own stops came "before the meeting point", and the app refused to share the ride. This is common now that the nearest stations are proposed (FR28, FR35) |
| 2026-12-26 | The load test in the automatic checks is shorter, and allows 1.5 times the limits of QR2. The limits in SPEC.md stay | Decided by the author: the checks took too long, and failed on slow GitHub machines although the app hadn't changed (#90) |
| 2026-12-26 | The simple view also leaves out the rain radar and the update during a trip | FR52 lists what it shows, and they aren't on the list (#92) |
| 2026-12-26 | The simple view keeps disruptions other than roadworks and jams, and the fuel stops of riders who entered a range | They can be a danger, or belong to a setting that still counts (#92, QR18) |
| 2026-12-26 | The app keeps the view when the rider chooses it, and together with entries or a ride. "Delete everything" goes back to the simple one | Otherwise the first search would give new riders the full view the next time (#92, FR29) |
| 2026-12-26 | The app calculates the mountain shadows itself, on a helper thread of the browser. It loads the heights of the map package once (about 2 MB), and only when the rider turns the shadows on | Pictures from the server would need one for every 5 minutes, and the server would learn which time the rider looks at. No new service or library is needed (FR53, QR11) |
| 2026-12-26 | The shadows on the map have steps of 5 minutes and one height every 200 m. Compared with the calculation behind the chart at 20,000 places and 8 times, they agree at 97.5 to 99.8% where both know the answer | Finer steps can't be seen. The differences are at the edges of the shadows, so the chart and the map can disagree there. When the winter sun is low, the map shows a little too much sun: at 342 places against 109 the other way, on 21 December at 15:30. The long shadow of a single narrow peak is drawn too short (FR53) |
| 2026-12-26 | Places are hatched as unknown if heights are missing within about 10 km towards the sun. These are mostly abroad or near the border. Farther out nothing is drawn, and the label says so | A missing mountain must not look like sun (FR53, QR18) |
| 2026-12-27 | Dryline asks FEDRO for changes every 3 minutes, from 110 seconds before its last successful request, instead of every 5 minutes from 5 minutes before it. After a failed request, it still looks back as far as needed | FEDRO's guide wants at most 5 minutes back (#116, C11). The overlap is for a server clock that is ahead of FEDRO's, because a skipped closure would be missing until the next full load. Tested with the live feed: times 4.5, 10, and 50 minutes back gave 3, 5, and 19 records, so FEDRO also answers older ones, and probably nothing was missed before (FR21) |
| 2026-12-27 | The first answer has 5 loops of different lengths, and `Show 5 more` sends the names and stops of the loops in the list, so that the answer has others. The server keeps nothing | Decided by the author (#102, FR2). Each answer stays independent, also with several instances (QR22) |
| 2026-12-27 | The more riders wait, the fewer routes each search may calculate: 400 alone, 75 while one waits, 23 while ten wait. The routes of the loops already in the list aren't counted. Three searches run at once instead of two. This replaces "takes the first good loop" from 2026-12-26 | One loop is too few for FR2, but always looking for five made the queue grow without end on GitHub's machines, which are about three times slower than ours. Now the queue finds its own balance. Measured with two searches per second: 95% ready within 2.9 s on four cores, and within 6.0 s on one. A third helper needs about 160 MB, and Valhalla allows three at once |
| 2026-12-27 | A loop without a pass gets the names of two places on its way, larger ones first, and never a name that is in the list already | "Round trip to the north" fits several loops. The places come from OpenStreetMap, which is in the map package anyway (#102) |
| 2026-12-27 | If a busy server finds no round trip, it answers "Try again in a minute" instead of an empty list. Not if a first search left out passes with an unknown status, because then the app offers those | It tried less, so "no good round trip" or "no more loops" could be wrong (FR2) |
| 2026-12-27 | Rides from A to B without a pass are named after places on the way too, such as "Way through Sursee and Zug" | The same names as for loops. Before, two ways could have the same name |
| 2026-12-27 | On phones, each ride in the list has a small still map: one grey picture from swisstopo, with the route drawn on top. It loads when the card is about 300 px from the screen | A second map engine per card would be slow. swisstopo gets the area of each ride that the rider scrolls to, also if they never open the map, so the privacy notice says it (#103, QR6, QR12) |
| 2026-12-27 | The small maps are paler than the original | At this size, the black names and roads compete with the route and the warnings below (FR18) |
| 2026-12-27 | The rain at the arrival comes from MeteoSwiss, from the control run of ICON-CH1 (33 hours), then ICON-CH2 (5 days), as one picture for each hour. The map shows only one of the possible courses of the weather | Agreed by the author (#113). Measured: 190 MB and 17 s for all hours, 53 MB more memory, 95 MB at the peak, and 0.5 MB for all 120 pictures. In a comparison at 80 places over 5 days, over 99% of the hours with rain agreed with Open-Meteo's copy of the same models within one colour (FR54, QR26) |
| 2026-12-27 | A new run is only used once it is complete, and the pictures aren't kept on disk. After an error, loading goes on where it stopped | Mixed runs could show the same shower twice. After a restart, the hours are there again within about a minute (C7) |
| 2026-12-27 | The rain at the arrival counts as old 3 hours after the server last knew that it was the newest, or if its run began over 12 hours ago. After 24 hours, it is unknown. Unknown hours are hatched on the map | The same 3 hours as for other forecasts (QR18). The 12 hours show when MeteoSwiss itself stops, because normally the next run is there after at most 9 |
| 2026-12-27 | The box says when the forecast began, and that showers can be elsewhere. The app asks again after 5 minutes if an hour is unknown or an error came, otherwise after 30 | Found in the review: after a short gap in the network or a restart of the server, the app said "no forecast" for 30 minutes (QR7, QR9) |
| 2026-12-27 | Rain and shadows share one box and one time. While a new picture of the shadows is calculated, the rain waits for it | Two times in one box would be confusing (#113) |
