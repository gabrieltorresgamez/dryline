# Dryline: specification

Status: 26 December 2026. Numeric targets are provisional unless section 7 gives a test result. Technologies are chosen in [TECHNOLOGIES.md](TECHNOLOGIES.md).

## 1. Purpose

Dryline answers one question: **"I'm free on Saturday from 9 to 5. Where should I ride?"**

It suggests enjoyable motorcycle routes in Switzerland and ranks them by riding quality and by the weather the rider will meet at each point along the way. It is made for the author and friends, and may be offered to the public. It is free, has no ads, and stores no user data.

### Out of scope

User accounts, group voting, push alerts, in-app user reports, turn-by-turn navigation, payments, advertising, and social features.

### Terms

| Term | Meaning |
|---|---|
| Curated loop | A hand-picked round trip that is maintained with the project |
| Arrival window | The earliest to latest time the rider is expected at a point |
| Meeting point | The public start of a shared ride |
| Host | Anyone who runs an instance of the app |
| Instance | One running container |
| Map package | The prepared routing, road height, fuel station, and rest stop data that instances load |

## 2. Functional requirements

**Must** is needed for the finished product, **Should** is important, and **Could** is optional. IDs are stable and don't imply an order. FR11, FR41, and FR42 were dropped, and their IDs aren't used again.

### Planning

| ID | Priority | Requirement |
|---|---|---|
| FR1 | Must | The user can enter a start location, date, time window, maximum riding time, and planned breaks. Without breaks entered, the app uses a default and shows it. |
| FR2 | Must | The system generates round trips by choosing suitable passes and curvy roads, and avoids motorways. It suggests at least 5 clearly different ones where the roads allow it, and more on request. At least one uses 85–100% of the maximum riding time if possible, and others can be shorter, down to about half. If there are fewer than 3 round trips, it adds rides to a pass and back on the same road, and says so. If there are fewer than 5 clearly different round trips, it adds ones that share up to 80% of their road with another. A round trip doesn't look like several rides joined together, unless there would otherwise be fewer than 3 rides, or it has the most passes. With chosen passes (FR62), there can be fewer than 5 rides, and they can share more of their road. Each ride, including breaks, fits the time window. |
| FR3 | Must | The system suggests curated loops, including the ride there and back, if they fit the time window. The ride there and back is at most half of the riding time. |
| FR4 | Must | The user can add, move, and remove waypoints. |
| FR5 | Should | The user can plan a route from A to B. |
| FR6 | Should | The user can set preferences for curviness, motorways, tolls, and unpaved roads. |
| FR7 | Could | The user can plan multi-day tours. |
| FR37 | Must | Desktop supports planning, sharing, and export. Mobile supports the same, plus trip updates at a stop once they are available (FR20). |
| FR38 | Must | If location access is unavailable, the user can set their position on the map. |
| FR47 | Must | The app states that it is a planning aid, that road signs and actual conditions take precedence, and that it must not be operated while riding. |
| FR49 | Must | Routes stay within Switzerland. If a start location or imported route lies outside the covered area, the app says so. |
| FR48 | Could | In a later version, routes can go up to about 50 km beyond the Swiss border. |
| FR52 | Should | The user can switch between a simple and a full view, and the choice is kept on the device. The simple view shows only the start, date, times, longest riding time, round trips, the suggested rides with their reason, the map, the weather along the ride, what to take, and sharing, saving, and GPX export. New users start with it, and people who already have saved rides or settings with the full view. Both views give the same rides for the same entries, open shared and saved rides completely, and show the same warnings, confirmations, data age, and safety notice. The simple view names settings that aren't at their default and offers to reset them. Switching keeps what was entered. The simple view also shows the day bar. The simple view also shows “Surprise me”. The simple view also shows the passport. The simple view also shows bans. The simple view also shows the screen for a stop during a trip (FR20), with everything on it. |
| FR55 | Should | On the first visit, the app says what it is for before it shows the form, and offers an example with real rides and the current forecast. Once closed, this doesn't appear again on that device. Shared rides open directly, without it. |

### Fuel and breaks

| ID | Priority | Requirement |
|---|---|---|
| FR8 | Should | The map shows fuel stations and rest stops along the route, with opening hours where known, when the user turns them on or has entered the range of the bike. |
| FR9 | Should | The user can enter the bike's full range and its remaining range at the start. |
| FR10 | Should | If the range is known, the system recommends fuel stops that keep a reserve (20% by default), and warns about stretches without a reachable station. |

### Weather and ranking

| ID | Priority | Requirement |
|---|---|---|
| FR12 | Must | The system estimates an arrival window for each point, which widens with riding time and planned breaks. |
| FR13 | Must | The system forecasts rain, temperature, and wind across each arrival window, adjusted for elevation. |
| FR14 | Must | The system ranks routes by weather and riding quality, and gives the reason for each suggestion, e.g. "dry until 16:00, 11 °C at the top". The more of a ride uses the same road out and back, the lower it ranks among rides with equally good weather. Rides that are found later, or added on request (FR2), are ranked among themselves and come after those already shown. |
| FR15 | Must | By default, a route meets the limits only if no rain (0 mm/h) is forecast at any point during its arrival window. Rain amounts are compared as rounded to 0.1 mm/h, and the rain probability is always shown beside them. If no route meets the user's limits, the system says so and shows the driest ones, clearly marked as over the limit. |
| FR16 | Must | The system suggests the best departure time within the time window. |
| FR17 | Should | The user can raise the rain limit, set other weather limits, and weigh weather against riding quality. |
| FR18 | Must | The system warns about thunderstorms, strong gusts, and possible ice. Ice is possible when 3 °C or less is forecast at the height of the road. |
| FR19 | Should | The map shows current rain radar with its timestamp. |
| FR20 | Should | At a stop during a trip, the user can update the forecast from their current position. A screen made for this first says whether the rest of the ride is fine, then what comes next: passes with their status, the next known fuel station, and the arrival at the end. If the ride has a warning or doesn't meet the weather limits, it offers up to three ways to go on, such as a drier way, a shortcut, or waiting, and the chosen way can be opened in a navigation app. The rest of the ride can always be opened in a navigation app. The position is read only when the user asks for an update, and is not followed. A saved ride opens on this screen between its departure and its planned end. |
| FR43 | Should | The system warns if part of the ride is after sunset, or if roads may still be wet from recent rain or snow. |
| FR51 | Should | Between routes with equally good weather, the system prefers the sunnier one, weighed against how much road is ridden twice (FR14). It shows where a route is sunny, cloudy, or in the shadow of mountains, without trees and buildings. Sunshine never outweighs rain, missing data, or warnings. |
| FR53 | Could | In the full view (FR52), the user can turn on mountain shadows on the map. While the user points at a place on a ride, the map shows the shadows at the estimated arrival there, otherwise those of the current time. It always says which time it shows, that trees and buildings aren't included, and where the shadows are unknown. |
| FR54 | Could | While the user points at a place on a ride, the rain map shows the forecast for the hour of the estimated arrival there, otherwise the current radar. It always says which time it shows, and whether the rain is measured or forecast. |
| FR56 | Should | Above the suggested rides, the app shows for each of the next 5 days how good the best of these rides would be, by the weather along the whole ride. The user can switch the day. Beyond the forecast, it says when to check again. |
| FR57 | Could | The user can get one random ride instead of a list. It meets the user's weather limits and has no danger. If there is none, the app says so. |
| FR58 | Could | The user can mark passes as ridden, and see them as a list and on a map. They are kept on the device and in a link that the user can copy. Opening the link only adds passes. |
| FR59 | Should | For each ride, the app suggests what to take for the forecast weather. It never says that something isn't needed, and always says that this is a suggestion on top of full protective gear. |
| FR60 | Could | In the full view, the app shows how often a dry forecast was right, for which period and places, and that the chance for a whole ride is lower. |
| FR62 | Could | In the full view (FR52), the user can choose passes that a round trip must include, in any order. The system suggests different ways to ride them, by the same rules for time, weather, and road status as other round trips. If not all of them fit, it says how long they need, and suggests rides with as many as possible, naming the missing ones. |
| FR44 | Must | For dates or parts of a ride beyond the forecast, the system suggests routes without weather ranking and says that no forecast is available yet. |

### Road status

| ID | Priority | Requirement |
|---|---|---|
| FR21 | Must | The system avoids known closures and shows the source and age of each status. The map marks closed passes. To plan ahead, the user can include closed passes. Each ride over one then says that it is closed now, also when it is shared or exported. |
| FR22 | Must | Routes over passes with an unknown or expired status are left out by default. The user can include them after a clear warning. |
| FR61 | Must | The system avoids roads with a known ban at the estimated arrival, and says which road, when, and why. An own ride over such a road is shown with a warning that must be confirmed. |
| FR23 | Should | The system shows roadworks and major disruptions. |

### Saving and sharing

| ID | Priority | Requirement |
|---|---|---|
| FR24 | Must | The user can view a route on a map with its weather, including wind speed and direction, and elevation profile. |
| FR25 | Must | The user can import GPX, and export a personal GPX that includes the way from and to their start location. |
| FR26 | Must | All functions work without an account. |
| FR27 | Must | The user can share a ride by a link that contains the route, meeting point, date, and departure time. The link shows the current forecast and current warnings, and nothing is stored on the server. |
| FR28 | Must | When sharing, the system proposes the three fuel stations nearest to the user's start location, in any direction, as the meeting point. The user can choose one of them or another place. |
| FR35 | Must | A shared ride starts at the meeting point. Round trips also end there, and A-to-B routes end at a public place the user chooses. The link and shared GPX never contain the user's own start location or the way to and from it. |
| FR45 | Must | Share links carry a format version and stay under 4,000 characters. If a ride doesn't fit, the app offers the shared GPX instead. Damaged or outdated links give a clear message. |
| FR36 | Should | The user sees when to leave home to reach the meeting point on time. This is not shared. |
| FR50 | Could | The user can open a ride in Google Maps to check live traffic. The app first says that this sends the route to Google, and that Google may choose other roads. The ride starts at the meeting point if there is one, otherwise the user is told that their start location is included. |
| FR29 | Should | The user can save favourites, bike details, and preferences on their device, and export or delete them. The last start is kept there too. The user can also load an exported copy again. |
| FR30 | Should | When a saved ride is opened, the app shows on which of the next 5 days it meets the user's weather limits. |
| FR46 | Should | Saved and opened rides can be viewed offline, with their route, map area, and last forecast including its age. |

### Content management

| ID | Priority | Requirement |
|---|---|---|
| FR31 | Must | Curated loops and manual pass statuses are kept as files in a Git repository. Loops are stored as hand-picked waypoints and a description, and the app calculates the track from them. |
| FR32 | Must | Changes are published only after automatic checks of format, required fields, and whether a track can be calculated. |
| FR33 | Must | Each manual pass status has a source, a date, and an expiry date. An "open" status lasts at most 30 days from June to September and 7 days otherwise. A "closed" status stays until it is changed. A pass can also have a ban, with its times, an official source, and the date it was read. |
| FR34 | Could | Others can propose loops or corrections through the Git platform. The app itself collects nothing. |

### Use through an LLM

| ID | Priority | Requirement |
|---|---|---|
| FR39 | Could | An MCP endpoint lets an LLM suggest routes, check weather and pass status, find a meeting point, and create a share link or GPX. |
| FR40 | Could | The endpoint uses the same planning logic as the web app, and returns the same warnings, uncertainty, and data age. |

## 3. Quality requirements

Classified by the ISO/IEC 25010:2023 product quality model.

| ID | Characteristic | Subcharacteristic | Requirement |
|---|---|---|---|
| QR1 | Functional suitability | Functional correctness | Over at least 20 recorded rides, at least 80% of actual arrivals fall within the predicted window. The window is at most ±15% of the time since departure, including breaks, and never more than ±45 minutes. |
| QR2 | Performance efficiency | Time behaviour | For 95% of requests, curated suggestions appear within 3 seconds and generated routes within 10. |
| QR3 | Performance efficiency | Capacity | One instance meets QR2 with 100 active users who together start at most 2 route generations per second. |
| QR26 | Performance efficiency | Resource utilization | One instance runs with 2 GB of memory. Building the map package needs at most 4 GB and happens separately. |
| QR4 | Compatibility | Interoperability | Exported GPX 1.1 tracks open correctly in at least three common navigation apps or devices. |
| QR5 | Interaction capability | Learnability | At least 4 of 5 first-time users get a suggestion in under 1 minute, without instructions. |
| QR6 | Interaction capability | Inclusivity | The app meets WCAG 2.2 AA. |
| QR7 | Interaction capability | Self-descriptiveness | Forecasts always show their age and uncertainty. |
| QR21 | Interaction capability | Operability | At a stop during a trip, the main functions can be used with gloves (touch targets of at least 48 × 48 px) and read in sunlight. |
| QR8 | Reliability | Availability | On the author's instance, planning is available 99% of each month, excluding announced maintenance. |
| QR24 | Reliability | Availability | Each instance has a health endpoint, and reports ready only once its required data is loaded. |
| QR9 | Reliability | Fault tolerance | If a data source fails, the other functions keep working and the app says what is missing. |
| QR23 | Reliability | Fault tolerance | If one instance stops, new requests succeed on the others, and users lose no saved data. |
| QR10 | Reliability | Recoverability | After a total loss, the service can be restored within 4 hours from the image, its configuration, the map package, and the Git repository. |
| QR11 | Security | Confidentiality | The server stores no user data. It processes locations and routes only in memory, and its logs, including error logs, contain no IP addresses, locations, or routes. IP addresses are kept briefly in memory for rate limiting only. |
| QR12 | Security | Confidentiality | The app uses no tracking, and does not pass the user's IP address to data providers. The only exception is swisstopo, the Federal Office of Topography: the browser loads the map, address search, and elevation profile from it directly, and the privacy notice says so. Opening a ride in Google Maps (FR50) is the user's own choice after a notice. |
| QR13 | Security | Integrity | Only content changes that pass the automatic checks (FR32) and are approved by a maintainer can be published. |
| QR14 | Security | Resistance | Inputs and GPX files are validated and limited in size, and requests are rate-limited per instance. GPX files can't load outside content. The rider's IP address is taken from proxy headers only if the proxy is trusted (C6). |
| QR25 | Security | Resistance | The MCP endpoint is read-only and off by default. It has the same input checks as the web app and its own limit on total use. |
| QR15 | Maintainability | Modularity | Each data provider can be replaced without changing the ranking logic. |
| QR16 | Maintainability | Testability | The planning core can be tested with fixed times and data, without a network. Automated tests cover ranking, arrival windows, and fuel range. |
| QR17 | Flexibility | Adaptability | The layout suits desktop and mobile, from 360 px width, in the latest two versions of Chrome, Safari, Firefox, and Edge, including iOS Safari and Android Chrome. |
| QR20 | Flexibility | Installability | The app starts with a single command, without manual steps inside the container. If no map package is present, it downloads one and checks that it is complete and unaltered. |
| QR22 | Flexibility | Scalability | Several instances can run behind a load balancer without sticky sessions or communication between them. |
| QR18 | Safety | Fail safe | Missing or old data is never shown as "dry" or "open". Forecasts are marked as old 3 hours after they were last known to be the newest, and radar 20 minutes after it was measured. |
| QR19 | Safety | Hazard warning | Warnings for ice, thunderstorms, strong gusts, closures, and unknown pass statuses must be confirmed before the route can be exported or shared. |

## 4. Constraints

| ID | Constraint |
|---|---|
| C1 | The app is free, without ads or payments. |
| C2 | Running costs stay below CHF 30 per month. |
| C3 | All data sources permit this use, including by other non-commercial hosts. Commercial hosts need their own paid weather plan or another source. Sources are credited as listed in section 5, in the app, in GPX exports, and in MCP responses. |
| C4 | The app complies with Swiss data protection law, and with the GDPR where it applies. |
| C5 | The app runs as one Docker container and serves plain HTTP. HTTPS, the reverse proxy, and proxy logs are the host's responsibility. |
| C6 | All settings come from environment variables, including the port, public URL, trusted proxy, content repository and branch, map package source, provider keys and call limits, rate limits, MCP switch, and links to the host's legal and privacy notices. |
| C7 | Each instance keeps its own cache of forecasts, radar, and content, which can be deleted at any time. It holds no user data. |
| C8 | Instances regularly load new loops and pass statuses from the Git repository, without a rebuild or restart. |
| C9 | The documentation tells hosts what they are responsible for: HTTPS, data protection, data provider limits, and proxy logs, which should be turned off or contain no IP addresses. Hosts must state in their privacy notice that swisstopo receives the rider's IP address, the map area viewed, the addresses typed, and the routes whose elevation is shown. It also says that an LLM provider sees whatever its user types. |
| C10 | The code is licensed under AGPL-3.0, and the curated loops under CC BY-SA 4.0. Contributors agree to these licences. The app and the MCP endpoint link to the source code. |
| C11 | The server calls of all instances of one host together stay within each data provider's limits. Each instance has a configurable share. |
| C12 | The interface is in English only. |
| C13 | The map package is built separately from the running app, is updated regularly, and can be shared by all instances. |

## 5. Architecture

### Styles

| Part | Style |
|---|---|
| Backend | A stateless modular monolith with a hexagonal core. The planning core does no I/O and reaches every external source through a port. |
| Frontend | A local-first single-page app that can be installed on a phone, organised by feature, with one-way data flow. |
| Communication | A stateless HTTP API with JSON and a machine-readable contract. |

```text
 Browser                            LLM client
 favourites, bike, settings             |
 map, addresses, elevation (swisstopo)  |
      | HTTP/JSON                       | MCP
      v                                 v
+--------------- one container ----------------+
|  Web API <------------------- MCP endpoint   |
|  |      \                                    |
|  |       Planning core (no I/O)              |
|  |  routes | arrival windows | ranking | fuel|
|  |                 |                         |
|  |      Ports, one adapter per source        |
+----------------------------------------------+
  radar | routing | weather | passes | content
```

### Communication rules

- Private data sent to our server, such as locations, goes in the request body, never in the URL, so it stays out of proxy logs.
- Public data such as loops, pass statuses, and radar can be cached by browsers and proxies.
- Shared rides are stored after the `#` in the link, which browsers don't send to the server.

### Integration patterns

| Source | Pattern |
|---|---|
| Routing | Runs inside the container and uses the prepared map package. |
| Weather forecast | Cached by grid cell and forecast run. Several points are bundled into one request, and exact start locations are not sent. It is unclear how the provider counts them, so each point counts as one call. The provider gives temperatures for the height of the point it was asked for, so the app corrects them to the height of the road, using the heights in the map package. |
| Rain radar and rain forecast for the map | Downloaded on a schedule and served from the instance's cache. The app asks for all hours of a ride at once, so the server doesn't learn which place the rider looks at. |
| Loops and manual pass statuses | Pulled from Git on a schedule, validated, then swapped in as a whole. If the new version is invalid or Git can't be reached, the last valid one stays. The image contains a copy for the first start. |
| Pass closures | A replaceable adapter. A closure from any source counts as closed. Otherwise the manual status from Git applies, and without one the status is "unknown". |
| Road heights, fuel stations, and rest stops | Part of the map package. |
| Map background | Loaded by the browser directly from swisstopo. If it is unavailable, planning still works and the app says that the map is missing. |
| Elevation profile | Loaded by the browser directly from swisstopo, with at most 5,000 points per route, and kept with saved rides. If it is unavailable, the app says so. |
| Address search | Called by the browser directly from swisstopo. If it is unavailable, the user can set the position on the map or use their location. |

Every adapter translates external data into the app's own model and attaches its source and age. Live calls have a timeout, limited retries, and a circuit breaker.

### Data sources and credits

| Data | Source | Terms | Credit |
|---|---|---|---|
| Roads, fuel stations, rest stops | OpenStreetMap | ODbL. Map packages offered for download are under ODbL too. | © OpenStreetMap contributors, with a link to the licence |
| Map, addresses, elevation profile, road heights | swisstopo | Free, with fair use | © swisstopo |
| Forecast | Open-Meteo, from MeteoSwiss models | CC BY 4.0, free for non-commercial use | Open-Meteo and MeteoSwiss, with links |
| Radar and rain forecast for the map | MeteoSwiss | Open data, source must be named | Source: MeteoSwiss |
| Measured rain, to check old forecasts | MeteoSwiss | Open data, source must be named | Source: MeteoSwiss |
| Closures and roadworks | FEDRO | No raw data may be passed on to third parties | Data source: Federal Roads Office (FEDRO) Traffic Data Platform (TDP) |
| Curated loops | This project | CC BY-SA 4.0. Loops contain no OpenStreetMap track (FR31). | Dryline contributors |

### Principles

1. **Store no user data.** Personal data stays on the device or in the link.
2. **Any instance can answer.** Local state is only a cache that can be rebuilt.
3. **Unknown is never safe.** Missing data is shown as unknown.
4. **Every value carries its source and age.**
5. **The core knows no provider.** Dependencies point inwards.
6. **One planning logic.** The web app and MCP are two entrances to it.
7. **Fail in parts.** If the radar or the rain forecast for the map is down, planning still works.
8. **On the server, prefer preloaded data to live calls.** This helps speed, limits, and privacy.
9. **Explain every suggestion.** Ranking uses clear rules.
10. **Work in the browser where possible.** The server only does what needs its data or the shared planning logic.
11. **Start simple.** No database, queue, or shared cache until a measurement shows the need.

## 6. Accepted trade-offs

- Favourites don't sync between devices, and clearing the browser deletes them unless they were exported.
- The server sees a location briefly while it calculates a route.
- swisstopo sees the rider's IP address, the map area they view, the addresses they type, and the routes whose elevation they see. In return, instances don't store or serve maps or elevation profiles.
- Location access in the browser needs HTTPS. Over plain HTTP, FR38 applies.
- Each instance fetches its own data, so provider calls multiply. Rate limits also apply per instance.
- Instances can show different forecasts or pass statuses for a few minutes.
- Proposals made through the Git platform are public under the contributor's account.

## 7. Risks and open points

| Topic | Status |
|---|---|
| Pass closures | **Biggest risk.** The official traffic feed of the Federal Roads Office (FEDRO) is incomplete: on 26 December 2026 it listed only 1 of 12 closed passes that were checked. It can add closures, but a pass missing from it is never shown as open. Manual statuses are the main source until a complete source gives permission. FEDRO access needs a token and ends after six months unless extended. |
| Renewing pass statuses | **Not solved.** "Open" statuses expire after 7 or 30 days (FR33), so someone must check every open pass regularly, or its routes disappear. To be solved by the end of March 2027, before the high passes reopen. |
| Memory and load | The automatic checks run the container with a hard limit of 2 GB (QR26), first with nonstop routes from 100 clients, then with 1 search every 4 seconds, because GitHub's machines are too slow for the 2 per second of QR3. The forecasts of that test are made up, closed roads aren't part of it, and 100 real riders are untested. |
| Riding times | The tested routing engine is too optimistic. On five routes, Google Maps car times were 24–44% longer. Times are multiplied by 1.3, which is adjusted with recorded rides (QR1). |
