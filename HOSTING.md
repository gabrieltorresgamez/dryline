# Run your own Dryline

This guide is for people who want to run Dryline for themselves or for others.

## What you need

- A machine with Docker, 2 GB of memory, and about 2 GB of disk space.
- For building the map package: 4 GB of memory, 5 GB of free disk space, and [uv](https://docs.astral.sh/uv/). This can be another machine.
- If others can reach it: a domain, and a proxy that handles HTTPS, such as Caddy or nginx.

## Start it

There is no ready image yet, so build it yourself:

```sh
git clone https://github.com/gabrieltorresgamez/dryline && cd dryline
make map
docker build --tag dryline .
docker run --detach --name dryline --restart unless-stopped --memory=2g --memory-swap=2g \
  --user "$(id -u):$(id -g)" --publish 127.0.0.1:8000:8000 --volume "$PWD/data:/data" dryline
```

Run this as a normal user, not as root. Dryline then writes to the folder `data` as that user.

Open http://localhost:8000. If something is missing, `docker logs dryline` tells you why. For monitoring, `/api/health` says that Dryline runs, and `/api/ready` that it can plan rides.

The folder `data` holds nothing that you need to back up. It can all be downloaded or built again.

**New map data:** run `make map` again every few months, then restart the container. If you use `MAP_PACKAGE_URL`, delete the folder `map` in the data folder first.

**New version:** run `git pull`, build the image again, and start a new container with the same data folder. If `docker logs dryline` then says that it needs a new map package, run `make map` too, and restart. With `MAP_PACKAGE_URL`, the package at that address has to be a new one. Loops and pass statuses update on their own.

## Several instances

One instance is enough for about 100 active riders. With two, riders notice nothing when one stops, for example for a new version. They need no connection to each other, and any of them can answer any request.

Each one gets its own data folder, and all share the map package that `make map` built as in "Start it". With `MAP_PACKAGE_URL`, leave out the second `--volume`, and each one downloads its own.

```sh
docker network create dryline
for i in 1 2; do
  mkdir -p "data-$i"
  docker run --detach --name "dryline-$i" --network dryline --restart unless-stopped \
    --memory=2g --memory-swap=2g --user "$(id -u):$(id -g)" \
    --volume "$PWD/data-$i:/data" --volume "$PWD/data/map:/data/map:ro" \
    --env WEATHER_CALLS_PER_DAY=4500 dryline
done
```

The proxy sends requests only to instances that are ready. This is the whole `Caddyfile` for Caddy in the same network, with your domain instead of `:80`:

```caddy
:80 {
	reverse_proxy dryline-1:8000 dryline-2:8000 {
		lb_policy client_ip_hash
		health_uri /api/ready
		health_interval 5s
		lb_try_duration 5s
		fail_duration 10s
	}
}
```

`client_ip_hash` keeps each rider on one instance while it runs. Otherwise a page could ask the wrong one for its files during an update.

Set `TRUSTED_PROXIES` as described below, but to the network that this command shows:

```sh
docker network inspect dryline --format '{{(index .IPAM.Config 0).Subnet}}'
```

The limit `REQUESTS_PER_MINUTE` counts per instance.

**New version without a break:** replace one instance, wait until it is ready, then replace the other. The proxy always answers for the one that runs, so ask the instance itself. This prints `200` once it is ready:

```sh
docker exec dryline-1 python -c 'import urllib.request as r; print(r.urlopen("http://127.0.0.1:8000/api/ready").status)'
```

**New map data:** run `make map`, then restart the instances in the same way, soon after. Until then, they still use the old files.

## After a total loss

Everything comes back from this repository, the map package, and your settings. So keep a copy of your settings, with the FEDRO token, somewhere else. On a new machine, follow "Start it" with them. Building the map package takes the longest, so a copy of `data/map` saves time. Riders lose nothing, because their rides are only in their browsers.

## Settings

All settings are environment variables, for example `--env PORT=9000`. Every one is optional.

| Variable | Default | What it does |
|---|---|---|
| `PORT` | `8000` | The port inside the container |
| `LEGAL_NOTICE_URL` | none | Link to your legal notice, shown at the bottom |
| `PRIVACY_NOTICE_URL` | the one of the author | Link to your privacy notice, shown at the bottom. **Set it if others use your instance** |
| `TRUSTED_PROXIES` | none | Addresses or networks of your proxy, with commas, such as `172.17.0.1` |
| `REQUESTS_PER_MINUTE` | `60` | Searches and rain forecasts for the map that one address may ask for per minute. Two searches run at once, and more wait. `0` means no limit |
| `WEATHER_CALLS_PER_DAY` | `9000` | Your share of the 10,000 free calls a day to Open-Meteo. `0` turns the forecast off |
| `RADAR` | `true` | Fetches the MeteoSwiss rain radar every five minutes. `false` turns it off |
| `RAIN_FORECAST` | `true` | Fetches the MeteoSwiss rain forecast for the map, about 0.9 GB a day, and 190 MB after each start. `false` turns it off |
| `FEDRO_TOKEN` | none | Token for the list of closed roads. Without it, closed roads aren't checked |
| `CONTENT_REPOSITORY` | this project | Git repository with the loops and pass statuses. Empty: only those in the image |
| `CONTENT_BRANCH` | `main` | Branch of that repository |
| `MAP_PACKAGE_URL` | none | Address of a `manifest.json`, if the map package should be downloaded. It can't contain a user name or password |
| `SOURCE_URL` | this project | Link to the source code. If you change the code, the licence (AGPL-3.0) requires a link to your version |
| `PUBLIC_URL` | none | The address of your instance without a path, such as `https://dryline.example`. Needed for chatbots, and for the picture that chat apps show next to a link |
| `MCP_CALLS_PER_HOUR` | `0` | Lets chatbots use Dryline, with this many questions an hour from all of them together. `0` turns it off |
| `SHOW_DRAFTS` | `false` | Also shows loops that aren't approved yet, labelled "Draft" |

`DATA_DIR`, `WEB_DIR`, and `CONTENT_DIR` are already right in the container.

**Closed roads:** you get a free token for "Traffic situations" at [opentransportdata.swiss](https://opentransportdata.swiss). It ends after six months unless you extend it. Put it into a file that only you can read, and use `--env-file`, so that it isn't in your command history.

## Chatbots

Chatbots that support MCP can use Dryline to suggest rides, check the weather and passes, find a meeting point, and create a link to share. They can't change anything. This is off by default. To turn it on, set both variables, for example:

```
--env PUBLIC_URL=https://dryline.example --env MCP_CALLS_PER_HOUR=60
```

Then add `https://dryline.example/mcp` as a connector or MCP server in the chatbot. It needs no login, so anyone who knows the address can use it.

- The limit counts for each instance, and restarts with it. One search for rides can need up to 70 forecast calls, so a high limit uses up your share for the riders in the app.
- Many chatbots connect from the servers of their provider, often in the USA, and not from the rider's device. If your proxy only lets some countries through, they can't connect. Programs on the rider's own computer can.
- Your privacy notice has to mention it, see below.

## What you are responsible for

**HTTPS.** Dryline itself only speaks HTTP. Put a proxy in front of it. Without HTTPS, browsers also refuse to share the rider's position.

**Always HTTPS.** The proxy can also tell browsers to never use your domain without HTTPS again (HSTS). In Caddy, add `header Strict-Transport-Security "max-age=31536000"` to the site. In nginx: `add_header Strict-Transport-Security "max-age=31536000" always;`. **It is hard to undo:** for a year, browsers that saw it refuse the domain if HTTPS stops working, for example when a certificate runs out. Start with `max-age=300`, and raise it once everything works. Don't add `includeSubDomains` unless all your subdomains have HTTPS.

**The proxy.** Set `TRUSTED_PROXIES` to its address. Otherwise all riders count as one, and share one limit. Only name proxies that you control: Dryline believes the rider's address that they pass on. The proxy must add the address to `X-Forwarded-For`, as Caddy does on its own. In nginx, use `proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;`.

**Attacks.** Dryline limits what one address can use up, and refuses rides with more than 1,000 km in straight lines between the stops, or 2,500 km by road, but not an attack from many addresses. If your proxy or provider can limit requests or connections, turn that on for a public instance.

**Proxy logs.** Dryline writes no IP addresses, positions, or routes to its log. Your proxy usually logs IP addresses. Turn its access log off, or remove the addresses. In nginx: `access_log off;`. In Caddy, access logs are off unless you turn them on.

**Data protection.** Swiss law applies, and the GDPR may apply too. The built-in notice at `/privacy` names the author of Dryline as responsible and describes the author's own server, so it is wrong for yours. Publish your own privacy notice, and set `PRIVACY_NOTICE_URL` to its address. It has to say at least:

- who you are and how to reach you
- that your server receives the rider's IP address, the ride they enter, and the points of a GPX file they open, uses them only to answer, and doesn't store them. The address stays in memory for up to three minutes, to limit requests
- that the rider's browser loads the map, the address search, and the elevation from swisstopo, the Swiss Federal Office of Topography. swisstopo receives the IP address, the part of the map they look at, the area of each ride they see in the list, the map along rides they save or open, the addresses they type, and the routes whose elevation is shown
- that nothing goes to Google unless the rider opens a ride in Google Maps and confirms the notice before it. Google then receives the IP address, the start and the end of the ride, up to nine places between them, and whether the rider avoids motorways or tolls
- that your server asks Open-Meteo for forecasts. Open-Meteo gets areas of about 3 km, but nothing about the rider
- that a shared link contains the ride from the meeting point on. Your server doesn't keep it, but gets the ride whenever someone opens the link
- that Dryline uses no cookies and no tracking. The browser stores the chosen colours and panel width, the last entries except the places, saved rides with their start, the last five rides opened from a link or a file, and the map and heights along all of these. The rider can delete all of it in the app
- that the app sends saved rides to your server each time it is opened, to find days with good weather for them. Your server doesn't keep them

If you turn on `MCP_CALLS_PER_HOUR`, your notice also has to say that the provider of a chatbot sees everything that its user types, and all answers from Dryline, and that your server then receives the ride from this provider. You decide whether to offer it. Which provider to trust is up to the rider.

**Limits of the data providers.**

- **Open-Meteo** is free only for non-commercial use, with 10,000 calls a day. If you run several instances, the limit is for all of them together, so divide it with `WEATHER_CALLS_PER_DAY`. The count starts again after a restart. The server also asks every 10 minutes if there is a new forecast, which doesn't count towards the daily limit. Commercial hosts need a paid plan, which Dryline doesn't support yet.
- **swisstopo** is free with fair use.
- **FEDRO** allows no one to pass on its raw data, so don't publish it. It [allows 50 calls a minute](https://opentransportdata.swiss/en/limits-and-costs/), and more can cost money. It wants the whole list at most once a day, and in between only the changes of the last 5 minutes. One instance asks for changes every 3 minutes, never more than 5 times a minute, and fetches the whole list again after each restart. Several instances with the same token share these limits, and each one fetches the whole list. That is more than FEDRO wants, so ask them first whether each instance can have its own token. Keep the clock of your server synchronised: if it is more than a minute ahead, a new closure can be missed for up to a day.

**Credits.** The app names its sources, all of them on its page `/sources`. Leave these credits in place.

**The page "Sources and limits".** `/sources` is the same on every instance, and also says who is responsible for what. Read that part before you let others in. If you need to say more, link your own notice with `LEGAL_NOTICE_URL`.

**Safety.** Dryline is a planning aid. Don't remove its warnings.
