# FogWindow

[Open the live planner](https://ml2r3pnf6usnd22o5exmnrkzta0egjso.lambda-url.ap-south-1.on.aws/) · [Compare two fixed routes](https://ml2r3pnf6usnd22o5exmnrkzta0egjso.lambda-url.ap-south-1.on.aws/demo)

Would leaving earlier help you spend less time driving in poor visibility? FogWindow works backwards from an arrival deadline and compares conditions at the times you expect to pass each checkpoint.

## Try it
1. Search for Satara and Pune, then confirm the districts.
2. Pick tomorrow at 09:30 IST. Adjust the extra time for possible delays.
3. Compare the departures and open a numbered checkpoint to see its passing time and forecast hour.

## How ranking works
For trips between 5 and 650 km, the planner considers up to nine departures at 15-minute intervals. Each of eight checkpoints represents one eighth of the estimated journey time. For example, two readings below 1 km on a 120-minute trip contribute 30 estimated minutes. The 1 km threshold is a display choice. Missing forecasts exclude a trip from ranking. Ties favour the latest departure.

## AWS architecture

Python Lambda serves planner.html. /places searches GeoNames through Open-Meteo. /road samples the cumulative OSRM travel times and returns eight intervals and their midpoints. /weather batches eight visibility forecasts. The browser evaluates the nearest forecast hour per midpoint. The lowest estimated exposure wins, with the latest departure breaking ties. Point estimates cannot establish road safety. No live traffic. Demo services may throttle or fail. Town names go to Open-Meteo, coordinates to OSRM and Open-Meteo, and map tiles come from OpenStreetMap.


The dynamic planner uses one road route per search. The separate two-route demo uses stored geometry for Phaltan to Pune, with an optional detour via Baramati. The original city comparison remains at /city.

## Run locally
Use Python 3.12 with internet access. No pip dependencies are required.

```sh
python app.py
```

Open http://127.0.0.1:8080/ in a browser.

## Deploy
Zip the files at the repository root with app.py at the top level. Upload to AWS Lambda using Python 3.12, handler app.handler and a 20-second timeout. Configure a Function URL. A public URL allows anyone to invoke the function and can incur charges.

## Abuse and cost controls

The handler limits each source IP to 20 requests per minute per warm Lambda instance. Upstream JSON responses are capped at 2 MiB and cached for 15 minutes, with a 32-entry / 8 MiB cache per instance. These controls reduce repeat work but are not shared across Lambda instances, so they do not enforce a global quota. For a public deployment, set reserved concurrency (5 is a reasonable starting point to review against expected traffic), configure a billing alert, and use API Gateway throttling or CloudFront with AWS WAF for shared edge limits.

## Credits and licences
Town lookup via Open-Meteo and [GeoNames](https://www.geonames.org/). Leaflet is bundled with its licence.

Road geometry adapted from OSRM (https://project-osrm.org/) using © OpenStreetMap contributors, ODbL https://www.openstreetmap.org/copyright . routes.json distributed under ODbL. OSRM driving origin 74.43,17.99 to 73.86,18.52 with optional intermediate 74.576,18.151. Split geometry by cumulative annotated durations into 16 parts, use odd boundaries as samples and retain every fourth vertex plus endpoints. Map tiles by OpenStreetMap, Leaflet 1.9.4 BSD-2-Clause via unpkg. Forecast data https://open-meteo.com/ CC BY 4.0 https://creativecommons.org/licenses/by/4.0/ sampled and compared. Educational demo only. Review provider terms before scaling. AI coding assistance from ChatGPT / Codex with Ponytail guidance.
