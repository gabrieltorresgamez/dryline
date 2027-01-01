# Dryline: technology comparison

Status: 26 December 2026. **Bold** marks the choice. All choices are agreed.

"Tested" means it was run for this project. Everything else comes from documentation or general experience.

## How the options are evaluated

An option must pass the first three criteria. The other three decide between those that pass.

| # | Criterion | Based on |
|---|---|---|
| 1 | It does what the Must requirements need. | Section 2 of the [spec](SPEC.md) |
| 2 | Its licence, terms, and cost allow a free app that anyone can host non-commercially. | C1, C2, C3 |
| 3 | It keeps rider data away from others. The one accepted exception is swisstopo, a federal office, for the map, address search, and elevation profile. Links the rider chooses to open (FR50) don't count. | QR11, QR12 |
| 4 | It runs in one container with 2 GB of memory. | C5, QR26 |
| 5 | It is little work to build and maintain, with few separate services. | Principle 11 |
| 6 | It was tested here, or is widely used. | |

Each section ends with the rationale and what would change the choice.

## Routing engine

Needs: avoid motorways, prefer curves, close single roads per request, and run in 2 GB (QR26).

| Option | For | Against |
|---|---|---|
| **Valhalla** (C++) | Tested: 95% of routes in under 0.12 s, map build uses 2.6 GB. Has motorcycle routing with a curviness setting, and can close roads per request. Curviness only has an effect above 0.5. | No round trips, so we build them. Its travel time table uses a lot of memory and misses some results, so we use normal routes instead. Tested: planning then peaks at 0.8 GB. |
| GraphHopper (Java) | Tested: 95% of routes in under 0.25 s, map build uses 2.8 GB. Flexible routing rules. Has round trips. | Its round trips failed 24 of 40 requests and missed the distance. Best used from Java. |
| OSRM (C++) | Very fast. | Routing rules are fixed when the map is built, so rider preferences would need several maps. |
| BRouter (Java) | Small, with detailed profiles and elevation. | Made mainly for cycling, so we would write the motorcycle profile. Not tested. |

**Rationale:** Only Valhalla and GraphHopper can adapt to rider preferences and were tested (1, 6). Valhalla was faster and works inside the Python app (5). GraphHopper's main advantage, round trips, failed in the test. OSRM fails criterion 1, and BRouter was not tested because it would need its own motorcycle profile.

**Would change if:** route quality disappoints on real rides, or memory exceeds 2 GB once weather and the web app are added. GraphHopper is the fallback.

## Backend

| Option | For | Against |
|---|---|---|
| **Python with FastAPI** | Valhalla's Python package runs inside the app, so there is one program to start. For generated loops, the app starts three helper processes of its own, and another one for some minutes to calculate the usual ways ahead. Checks inputs and describes the API automatically. Good tools for weather data. | Slower for heavy calculations, though routing itself runs in C++. |
| TypeScript with Hono | One language for the whole app. | Valhalla would probably run as a second process. Fewer tools for weather data. |
| Java or Kotlin | Fast, and the natural choice with GraphHopper. | More code and memory. Little benefit without GraphHopper. |

**Rationale:** The choice follows from the routing engine: Python can run Valhalla in the same process, tested at about 180 routes per second (4, 5, 6). The others would need a second process or a different engine.

**Would change if:** we switch to GraphHopper. Then Java or Kotlin fits better.

## Web interface

| Option | For | Against |
|---|---|---|
| **Svelte** (with Vite) | Little code and small downloads, which helps on a phone. Made for interactive apps. | Fewer ready-made components than React. |
| React | Largest choice of components and help. | More code and larger downloads. |
| Vue | A middle way with good documentation. | No clear advantage over the other two here. |
| Astro | Very fast for pages that are mostly text, and can contain Svelte or React parts. | Made for content websites. The planner would still have to be written in Svelte, React, or Vue. |

**Rationale:** Dryline is mostly one interactive screen: the map, route, weather, and settings change together and must work offline (FR46). Astro sends little code by keeping most of a page static, but here most of the page is interactive, so it would add a layer without saving much (5). Among the other three, Svelte needs the least code. This is a judgement, not a test.

**Would change if:** we want many public text pages, such as one per loop or pass that people find through search. Astro could then serve those pages and reuse the Svelte parts.

## Visual design

| Option | For | Against |
|---|---|---|
| **TORRES.** (the author's design system) | Light, dark, and two high-contrast themes, which help with WCAG and sunlight (QR6, QR21). No tracking, self-hosted fonts, MIT licence. Its system "Helvetia Rail" is made for Dryline, with rules for warnings, charts, and the map. | It is only tokens, fonts, and rules, without components for Svelte. |
| A ready-made Svelte component library | Forms and dialogs exist already. | Looks generic, adds a dependency, and must be restyled for high contrast. |
| Own design from scratch | Fits exactly. | Most work. |

**Rationale:** Its colours, type, and themes suit the app, and the missing parts can be built from them (5). Only `foundation.css`, `tokens.css`, and the fonts are used, and the few components are built in Svelte. The additions Dryline needs are in [AGENTS.md](AGENTS.md).

**Would change if:** building the forms and dialogs takes too long. Then an unstyled Svelte library with the TORRES. tokens.

## Map display

| Option | For | Against |
|---|---|---|
| **MapLibre GL JS** | Smooth vector maps, good on phones, and works with swisstopo's ready-made map styles. | Needs WebGL. Larger than Leaflet. |
| Leaflet | Small and simple. | Made for image tiles, so vector maps need plugins. |
| OpenLayers | Very complete, also for Swiss coordinates. | Harder to learn, and most features aren't needed. |

**Rationale:** All three pass the first three criteria. MapLibre fits best because swisstopo publishes its vector map styles for it (5), and vector maps stay sharp on phones.

**Would change if:** many riders' devices can't show it. Then Leaflet with image tiles.

## Map background

| Option | For | Against |
|---|---|---|
| **swisstopo map, loaded directly by the browser** | Official Swiss map, free, and nothing to host or update. Fair use covers an average of 20,000 users a day. | swisstopo sees rider IP addresses and the area they view. If swisstopo is down, the map is missing. |
| swisstopo map, hosted by us | Same map, and rider data stays with the host. | 1 GB to store and update, or 2.5 GB with hill shading. |
| PMTiles with OpenStreetMap data | Matches the routing data exactly, and also covers areas outside Switzerland. | We build, style, and host the map ourselves. |
| OpenMapTiles with a tile server | Widely used, with many styles. | Needs another service in the container. |

**Rationale:** It is the least work and keeps the server small (4, 5). The privacy cost is accepted because swisstopo is a federal office, and the privacy notice names it (3).

**Would change if:** swisstopo limits our use or a host needs full privacy. The same map can then be hosted by us. Routes outside Switzerland (FR48) would need OpenStreetMap data.

## Weather forecast

| Option | For | Against |
|---|---|---|
| **Open-Meteo** | Simple to use. Offers the MeteoSwiss models at 1–2 km for up to 5 days, with a rain probability. | Free only for non-commercial use, up to 10,000 calls a day. |
| MeteoSwiss open data, directly | The official source. Local forecasts for about 6,000 places, updated hourly. | Raw model files need processing, and the ready-made places may not cover every pass. |
| MET Norway | Free, up to 20 requests a second. | Probably less detailed in the Alps. Not checked. |

**Rationale:** Open-Meteo gives the detailed Swiss models with the least work (5), and returns the rain probability that QR7 needs. MeteoSwiss directly has the same source but more processing.

**Would change if:** the app outgrows the free limits, or a host is commercial. Then MeteoSwiss directly.

## Elevation

Two needs: the elevation profile (FR24), and the height of the road for temperature and ice warnings (FR13, FR18).

**Elevation profile**

| Option | For | Against |
|---|---|---|
| **swisstopo profile service, called directly by the browser** | Tested: a 4,000-point route took 0.2 s, and four passes were within 4 m of their official height. Nothing to store. | swisstopo sees the route. At most 5,000 points per request. Switzerland only. |
| Valhalla with SRTM tiles | Runs in the container and covers areas outside Switzerland. | Adds data to the map package and memory use. Less precise in the Alps. |
| swisstopo height model DHM25/200m, hosted by us | Official and small. | One height every 200 m is too coarse to draw a mountain road. |
| swisstopo height model swissALTI3D, hosted by us | The most precise. | Hundreds of GB for the whole country. |

**Rationale:** It is precise, needs nothing on the server (4, 5), and follows the choice already made for the map and address search (3).

**Would change if:** the server itself needs profiles, for example for the MCP endpoint, or routes leave Switzerland (FR48). Then Valhalla with SRTM tiles.

**Road height for temperatures**

The server ranks routes before the browser shows them, so it needs these heights itself. Open-Meteo corrects the temperature only to the point it was asked for. Forecasts are shared per grid cell, and in a test at Klausen, two points about 1 km apart differed by 2.6 °C.

| Option | For | Against |
|---|---|---|
| **swisstopo height model DHM25/200m, in the map package** | Tested on five pass roads against the profile service: 95% of points were within 25 m, which is about 0.2 °C, and the worst was 73 m off. An 18 MB file, free to use and share. | Switzerland only. |
| Valhalla with SRTM tiles | Also covers areas outside Switzerland. | Much more data. Not tested. |
| Ask Open-Meteo for every point of a route | No height data needed. | Far more calls, and forecasts can't be shared between routes. |

**Rationale:** It is accurate enough for temperatures, small, and needs no calls while planning (4, 5, 6).

**Would change if:** routes leave Switzerland (FR48). Then Valhalla with SRTM tiles.

## Rain radar

| Option | For | Against |
|---|---|---|
| **MeteoSwiss open data** | Official Swiss radar, updated every 5 minutes. | We turn the data into map images ourselves. |
| RainViewer | Ready-made map images. | Only for personal, educational, and small community use. No guarantee. |
| Open-Meteo rain forecast only | No extra source. | Not a radar, so FR19 isn't met. |

**Rationale:** MeteoSwiss is official and open. RainViewer's terms don't clearly allow a public app (2), and a forecast isn't a radar (1).

**Would change if:** preparing the images proves too much work. FR19 is only a Should, so it can wait.

## Rain forecast on the map

| Option | For | Against |
|---|---|---|
| **MeteoSwiss open data, ICON-CH1 and ICON-CH2** | The same source as the radar, about 1 km for 33 hours, then 2 km for five days. numpy can read the files. | About 0.9 GB a day for each instance. We turn the data into map images ourselves. |
| MeteoSwiss forecast from the radar | Better for the next hours. | Only on request. The open data is announced, but had no files on 27 December 2026. |
| Open-Meteo | We use it for the rides already. | Only single points, so a map would need thousands of calls. |

**Rationale:** Official, open, and no new service (3, 5). It is only for the map. The rides and their warnings still use Open-Meteo.

**Would change if:** MeteoSwiss publishes its forecast from the radar. It would then be better for the next 6 hours.

## Address search

| Option | For | Against |
|---|---|---|
| **swisstopo search, called directly by the browser** | Made for Swiss places and addresses, with nothing to build. A quick test found Sattelegg. | swisstopo sees what riders type, and their IP address. Switzerland only. |
| swisstopo search, through our server | Same results, and rider IP addresses stay hidden. | More work for the server, and all riders share one request limit. |
| SQLite text search on OpenStreetMap places | No outside service. | We build it, and it handles typos less well. |
| Photon | Good search with typo tolerance. | A separate Java service that needs more memory. |

**Rationale:** Planning needs only the chosen position, not the search itself, so the search stays in the browser (5). The privacy cost is accepted as for the map (3).

**Would change if:** swisstopo limits our use, or routes outside Switzerland are added (FR48).

## LLM access (MCP)

| Option | For | Against |
|---|---|---|
| **Official Python SDK** | Maintained with the standard, fits into the Python backend, and includes a simple server class. | Fewer extras than FastMCP. |
| FastMCP (separate package) | More features and convenience. | One more dependency for a read-only endpoint. |
| Official TypeScript SDK | Good if the backend is TypeScript. | A second language if it isn't. |

**Rationale:** The endpoint only needs a few read-only functions, so the official SDK is enough (5).

**Would change if:** we need something only FastMCP offers.

## Closures and traffic

| Option | For | Against |
|---|---|---|
| **Manual statuses, plus the FEDRO feed** | No licence problem for manual statuses. FEDRO is official and adds roadworks and some closures. | Manual work. FEDRO listed only 1 of 12 closed passes. |
| Google Routes API | Good live traffic. | Its terms forbid use with a non-Google map. It returns routes and traffic, not a list of closures. With traffic, 5,000 calls a month are free, then USD 10 per 1,000. |
| TomTom Traffic Incidents | Returns incidents as data. 2,500 free calls a month. | Pass coverage and terms are unchecked. Each host needs a key. |
| IG Alpenpässe (alpen-paesse.ch) | Listed all 12 closed passes. | Needs written permission, and has no known API. |

**Rationale:** Google fails criterion 2: its terms rule out our map. IG Alpenpässe fails it until they give permission. TomTom is unchecked. Manual statuses are the only source that clearly passes, and FEDRO adds to them.

**Would change if:** IG Alpenpässe gives permission. It would then be the main source.
