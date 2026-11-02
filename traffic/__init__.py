"""Smart Traffic Monitor - AI traffic monitoring package.

Modules (read them in this order to understand the system):
    config      -> loads config.yaml and secrets from .env
    conditions  -> detects night / fog and enhances the image
    speed       -> converts pixel movement into km/h
    detector    -> YOLO vehicle detection, tracking, counting, speed
    congestion  -> occupancy + speed  ->  GREEN / YELLOW / RED
    causes      -> guesses WHY the road is blocked
    alerts      -> smart timer + Telegram notifications
    privacy     -> blurs faces and license plates
    emergency   -> ambulance / fire-truck detection
    traffic_light / simulation -> adaptive signal timing + failure fallback
    storage / reporter -> save numbers (never video) and send them to the server
    predictor   -> forecast jams by time of day
    routing     -> suggest alternative routes to drivers
"""
