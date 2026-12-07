import json, urllib.request
u = ('https://api.open-meteo.com/v1/forecast?latitude=-20,-23,-22,-31.9&longitude=126,117,119,115.9&hourly=temperature_2m,dew_point_2m,relative_humidity_2m,'
     'dew_point_925hPa,dew_point_850hPa,surface_pressure&forecast_days=3&timezone=Australia%2FPerth&models=')
for m in ['ukmo_global_deterministic_10km', 'ecmwf_ifs025']:
    d = json.load(urllib.request.urlopen(u + m))
    for x in d:
        h = x['hourly']; t = h['time'].index('2026-12-07T20:00') if '2026-12-07T20:00' in h['time'] else 20
        print(m[:5], x['latitude'], x['longitude'], {k: h[k][t] for k in h if k != 'time'})
