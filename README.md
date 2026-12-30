# Dryline

Dryline suggests motorcycle rides in Switzerland by how good the roads are to ride, and whether you stay dry. It is free, has no accounts, and stores nothing about you.

<img src="https://raw.githubusercontent.com/gabrieltorresgamez/dryline/dd625992b60ad8e9c828b15d7087806f73286f9ea4888c5201d3337cc228797f/readme/desktop.png" width="71%" alt="A round trip from Zürich over Staffelegg and Böhler on a map, with its warnings, its heights, and the weather at one place"> <img src="https://raw.githubusercontent.com/gabrieltorresgamez/dryline/dd625992b60ad8e9c828b15d7087806f73286f9ea4888c5201d3337cc228797f/readme/phone.png" width="25%" alt="The suggested rides on a phone: the next 5 days, and the best ride with a small map, its times, its weather, and its warnings">

*The weather in these pictures is made up.*

Enter a start, a date, and your times, and Dryline suggests round trips with the reason for each one, the weather along the way, what to take with you, and warnings. A bar above them shows which of the next 5 days is best for these rides. If you don't want to choose, "Surprise me" picks one. If you already know which passes you want, choose them in any order, and Dryline finds different ways to ride them. Dangers such as closed roads, ice, or thunderstorms are red and come first, and everything else to check is yellow. You can share a ride, save it, or load it into your navigation device as GPX. The map marks closed passes, and you can plan rides over them for later. At a stop on the way, Dryline checks the rest of the ride from where you are, and says whether to go on, wait, or take a shorter way. "Your passport" keeps stamps of the passes that you have ridden.

It starts with a simple view. **More options** adds your own weather limits, rides from A to B, stops, fuel stations, rain and mountain shadows on the map, and more. Both views give the same rides and the same warnings.

It works on phones and computers, in light, dark, and high contrast. Beside the map, you can drag the edge of the panel to resize it, or hide it to see more of the map.

**This is a beta.** The predicted arrival times haven't been compared with recorded rides yet, and many passes have no current status. Dryline then calls them "unknown", never "open". The pass status is best effort: a closure can be missing, so check the official road information before you ride.

It is a planning aid: road signs and actual conditions always come first.

## How it works

The planning runs in one container. The browser gets the map, addresses, and elevation profiles straight from swisstopo.

![Diagram of Dryline: one container holds the planner, the web API, and the MCP endpoint. The planner gets roads and heights from the map package, forecasts from Open-Meteo, closed roads from FEDRO, and loops and pass statuses from a Git repository. MeteoSwiss rain pictures go straight to the web API. The browser gets the rides and rain pictures from the web API and map data from swisstopo, and gives a ride to Google Maps only if the rider opens it. Chatbots get the same rides over MCP.](docs/architecture.svg)

## More

- **Run it yourself:** [HOSTING.md](HOSTING.md)
- **What it does and why:** [SPEC.md](SPEC.md) and [TECHNOLOGIES.md](TECHNOLOGIES.md)
- **Propose a loop or a correction:** [CONTRIBUTING.md](CONTRIBUTING.md)
- **Known limits and decisions:** [DECISIONS.md](DECISIONS.md)
- **What comes next, ideas, and bugs:** [issues](https://github.com/gabrieltorresgamez/dryline/issues)

The code is under the [AGPL-3.0](LICENSE), and the loops under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/).
