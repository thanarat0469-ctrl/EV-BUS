# -*- coding: utf-8 -*-
"""
PSRU SMART RIDE - Digital Twin Dashboard
ระบบจำลองรถรับส่งภายในมหาวิทยาลัย พร้อม AI จัดสรรรถและจัดลำดับเส้นทางอัจฉริยะ (Smart Carpooling & Detour AI)
แผนที่อ้างอิงพิกัดสถานที่ในวิทยาเขตทะเลแก้ว และใช้เส้นทางถนนจาก OpenStreetMap/OSRM
"""
from flask import Flask, jsonify, request, render_template_string
from copy import deepcopy
import math
import threading
import time
import json
import urllib.request
import urllib.parse

app = Flask(__name__)
LOCK = threading.Lock()

AVERAGE_SPEED_KMH = 15
MAX_ACCEPTABLE_DETOUR_M = 800   # ระยะอ้อมสูงสุดที่ยอมรับได้เมื่อแวะรับระหว่างทาง (เมตร)
MAX_EXTRA_DELAY_MIN = 6         # เวลาล่าช้าเพิ่มเติมสูงสุดของผู้โดยสารบนรถ (นาที)
QUEUE_WAIT_ESTIMATE_MIN = 5

# พิกัดสถานที่ในวิทยาเขตทะเลแก้ว (WGS84)
LOCATIONS = {
    "ประตู 3": {"x": 120, "y": 450, "lat": 16.8239375, "lon": 100.2155625, "plus_code": "R6F8+H6W"},
    "อาคารทีปวิชญ์": {"x": 350, "y": 340, "lat": 16.8286875, "lon": 100.2050625, "plus_code": "R6H4+F25"},
    "อาคารพิบูลวิชญ์": {"x": 520, "y": 360, "lat": 16.8276875, "lon": 100.2108125, "plus_code": "R6H6+38G"},
    "คณะวิทยาศาสตร์และเทคโนโลยี": {"x": 760, "y": 250, "lat": 16.8280625, "lon": 100.2149375, "plus_code": "R6H7+6XG"},
    "คณะพยาบาลศาสตร์": {"x": 650, "y": 470, "lat": 16.8276875, "lon": 100.2101875, "plus_code": "R6H6+33J"},
    "คณะมนุษยศาสตร์และสังคมศาสตร์": {"x": 250, "y": 180, "lat": 16.8260625, "lon": 100.2066875, "plus_code": "R6G4+CMX"},
    "หอพักทะเลแก้ว อาคาร 3": {"x": 850, "y": 470, "lat": 16.8258125, "lon": 100.2169375, "plus_code": "R6G8+8Q2"},
    "หอสมุด (สำนักวิทยบริการฯ)": {"x": 790, "y": 310, "lat": 16.8288125, "lon": 100.2143125, "plus_code": "R6H7+GPG"},
    "หอประชุมศรีวชิรโชติ": {"x": 430, "y": 150, "lat": 16.8298125, "lon": 100.2073125, "plus_code": "R6H4+WW8"},
    "ศูนย์อาหาร ตึก ร": {"x": 600, "y": 390, "lat": 16.8278125, "lon": 100.2113125, "plus_code": "R6H6+4GC"},
    "สนามกีฬาพระองค์ดำ": {"x": 900, "y": 520, "lat": 16.8316875, "lon": 100.2124375, "plus_code": "R6J6+MX5"},
    "คณะเทคโนโลยีอุตสาหกรรม": {"x": 980, "y": 250, "lat": 16.8348125, "lon": 100.2138125, "plus_code": "R6M7+WGW"},
    "คณะเทคโนโลยีการเกษตรและอาหาร": {"x": 430, "y": 510, "lat": 16.8253125, "lon": 100.2118125, "plus_code": "R6G6+4PP"},
    "อาคารแปรรูปอาหารและพัฒนาผลิตภัณฑ์": {"x": 310, "y": 500, "lat": 16.8259375, "lon": 100.2075625, "plus_code": "R6G5+92X"},
    "โรงผลิตอาหารสัตว์": {"x": 360, "y": 550, "lat": 16.8255625, "lon": 100.2083125, "plus_code": "R6G5+68C"},
    "โรงรีดนมโค": {"x": 260, "y": 550, "lat": 16.8255625, "lon": 100.2078125, "plus_code": "R6G5+649"},
}

ROADS = [
    ["ประตู 3", "อาคารทีปวิชญ์", "หอประชุมศรีวชิรโชติ", "คณะมนุษยศาสตร์และสังคมศาสตร์"],
    ["อาคารทีปวิชญ์", "อาคารพิบูลวิชญ์", "ศูนย์อาหาร ตึก ร", "คณะพยาบาลศาสตร์"],
    ["อาคารพิบูลวิชญ์", "คณะวิทยาศาสตร์และเทคโนโลยี", "หอสมุด (สำนักวิทยบริการฯ)"],
    ["คณะพยาบาลศาสตร์", "คณะเทคโนโลยีการเกษตรและอาหาร", "อาคารแปรรูปอาหารและพัฒนาผลิตภัณฑ์", "โรงผลิตอาหารสัตว์", "โรงรีดนมโค"],
    ["คณะวิทยาศาสตร์และเทคโนโลยี", "สนามกีฬาพระองค์ดำ", "คณะเทคโนโลยีอุตสาหกรรม"],
    ["ศูนย์อาหาร ตึก ร", "หอพักทะเลแก้ว อาคาร 3"],
]

SCENARIOS = [
    {"id": 1, "title": "สถานการณ์ที่ 1: รถจอดรออยู่จุดรับพอดี (ระยะทาง 0 ม.)", "description": "ผู้โดยสาร 2 คน เรียกจากอาคารทีปวิชญ์ ไป หอประชุมศรีวชิรโชติ", "pickup": "อาคารทีปวิชญ์", "destination": "หอประชุมศรีวชิรโชติ", "passengers": 2},
    {"id": 2, "title": "สถานการณ์ที่ 2: ผู้โดยสารกลุ่มใหญ่ 7 คน (กรองรถที่นั่งไม่พอ)", "description": "นักศึกษา 7 คน เรียกจากคณะวิทยาศาสตร์ฯ ไป สนามกีฬาพระองค์ดำ", "pickup": "คณะวิทยาศาสตร์และเทคโนโลยี", "destination": "สนามกีฬาพระองค์ดำ", "passengers": 7},
    {"id": 3, "title": "สถานการณ์ที่ 3: แวะรับระหว่างทาง - Carpool ทางเดียวกัน", "description": "ผู้โดยสาร 2 คน เรียกจากสนามกีฬาพระองค์ดำ ไป คณะเทคโนโลยีอุตสาหกรรม", "pickup": "สนามกีฬาพระองค์ดำ", "destination": "คณะเทคโนโลยีอุตสาหกรรม", "passengers": 2},
    {"id": 4, "title": "สถานการณ์ที่ 4: คนละเส้นทาง - ส่งคนบนรถก่อน (Drop-off First)", "description": "ผู้โดยสาร 3 คน เรียกจากประตู 3 ไป คณะมนุษยศาสตร์ฯ", "pickup": "ประตู 3", "destination": "คณะมนุษยศาสตร์และสังคมศาสตร์", "passengers": 3},
    {"id": 5, "title": "สถานการณ์ที่ 5: เรียกรถใกล้จุดจอดรถที่มีผู้โดยสารเดิม", "description": "ผู้โดยสาร 4 คน เรียกจากอาคารพิบูลวิชญ์ ไป ศูนย์อาหาร ตึก ร", "pickup": "อาคารพิบูลวิชญ์", "destination": "ศูนย์อาหาร ตึก ร", "passengers": 4},
    {"id": 6, "title": "สถานการณ์ที่ 6: กลุ่มใหญ่สูงสุด 8 คน โซนคณะพยาบาลฯ", "description": "ผู้โดยสาร 8 คน เรียกจากคณะพยาบาลศาสตร์ ไป คณะเทคโนโลยีการเกษตรและอาหาร", "pickup": "คณะพยาบาลศาสตร์", "destination": "คณะเทคโนโลยีการเกษตรและอาหาร", "passengers": 8},
    {"id": 7, "title": "สถานการณ์ที่ 7: ขอร่วมทางเพิ่มบนรถที่มีคนเยอะ (เช็กความจุ 12 ที่นั่ง)", "description": "ผู้โดยสาร 3 คน เรียกจากคณะเทคโนโลยีการเกษตรฯ ไป โรงผลิตอาหารสัตว์", "pickup": "คณะเทคโนโลยีการเกษตรและอาหาร", "destination": "โรงผลิตอาหารสัตว์", "passengers": 3},
    {"id": 8, "title": "สถานการณ์ที่ 8: เดินทางระยะสั้นโซนฟาร์มเกษตร", "description": "ผู้โดยสาร 1 คน เรียกจากโรงผลิตอาหารสัตว์ ไป โรงรีดนมโค", "pickup": "โรงผลิตอาหารสัตว์", "destination": "โรงรีดนมโค", "passengers": 1},
    {"id": 9, "title": "สถานการณ์ที่ 9: นักศึกษาหอพักเดินทางไปหอสมุด", "description": "ผู้โดยสาร 5 คน เรียกจากหอพักทะเลแก้ว อาคาร 3 ไป หอสมุด (สำนักวิทยบริการฯ)", "pickup": "หอพักทะเลแก้ว อาคาร 3", "destination": "หอสมุด (สำนักวิทยบริการฯ)", "passengers": 5},
    {"id": 10, "title": "สถานการณ์ที่ 10: ช่วงเวลาเร่งด่วน (รถเต็ม/ไม่ผ่านเงื่อนไข -> เข้าคิวรอ)", "description": "ผู้โดยสาร 8 คน เรียกจากศูนย์อาหาร ตึก ร ไป ประตู 3", "pickup": "ศูนย์อาหาร ตึก ร", "destination": "ประตู 3", "passengers": 8},
]

_DISTANCE_CACHE = {}

def haversine_distance(a, b):
    pa, pb = LOCATIONS[a], LOCATIONS[b]
    r = 6371000
    p1, p2 = math.radians(pa["lat"]), math.radians(pb["lat"])
    dp = math.radians(pb["lat"] - pa["lat"])
    dl = math.radians(pb["lon"] - pa["lon"])
    h = math.sin(dp/2)**2 + math.cos(p1)*math.cos(p2)*math.sin(dl/2)**2
    return 2*r*math.asin(math.sqrt(h))

def road_distance(a, b):
    if a == b:
        return 0.0
    key = tuple(sorted((a, b)))
    if key in _DISTANCE_CACHE:
        return _DISTANCE_CACHE[key]
    pa, pb = LOCATIONS[a], LOCATIONS[b]
    coords = f"{pa['lon']},{pa['lat']};{pb['lon']},{pb['lat']}"
    url = "https://router.project-osrm.org/route/v1/driving/" + coords + "?overview=false&alternatives=false&steps=false"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "PSRU-SMART-RIDE/1.0"})
        with urllib.request.urlopen(req, timeout=2.5) as response:
            data = json.loads(response.read().decode("utf-8"))
        if data.get("code") == "Ok" and data.get("routes"):
            distance = float(data["routes"][0]["distance"])
        else:
            distance = haversine_distance(a, b) * 1.25
    except Exception:
        distance = haversine_distance(a, b) * 1.25
    distance = round(distance, 1)
    _DISTANCE_CACHE[key] = distance
    return distance

def shortest_distance(start, end):
    if start == end:
        return 0.0
    graph = {k: [] for k in LOCATIONS}
    for road in ROADS:
        for a, b in zip(road, road[1:]):
            d = road_distance(a, b)
            graph[a].append((b, d))
            graph[b].append((a, d))
    dist = {k: float("inf") for k in LOCATIONS}
    dist[start] = 0
    seen = set()
    while len(seen) < len(LOCATIONS):
        cur = min((n for n in LOCATIONS if n not in seen), key=lambda n: dist[n])
        if dist[cur] == float("inf") or cur == end:
            break
        seen.add(cur)
        for nxt, cost in graph[cur]:
            if dist[cur] + cost < dist[nxt]:
                dist[nxt] = dist[cur] + cost
    return dist[end] if dist[end] != float("inf") else road_distance(start, end)

def route_sequence_distance(start_pos, stops_list):
    """คำนวณระยะทางรวมตามลำดับจุดจอด"""
    total = 0.0
    curr = start_pos
    for stop in stops_list:
        total += shortest_distance(curr, stop["place"])
        curr = stop["place"]
    return total

def estimate_minutes(distance_m):
    return distance_m / (AVERAGE_SPEED_KMH * 1000 / 60)

# โครงสร้าง stops เก็บเป็นรายการงาน: {"place": ชื่อสถานที่, "type": "pickup"|"dropoff", "req_id": id, "passengers": จำนวนคน}
INITIAL_VEHICLES = [
    {"id":"รถไฟฟ้าคันที่ 1","capacity":12,"occupancy":6,"distance_to_pickup":180,
     "heading_to":"อาคารพิบูลวิชญ์","status":"กำลังให้บริการ","stops":[],
     "extra_delay_min":1,"position":"อาคารพิบูลวิชญ์","target":None,"progress":0.0,"color":"#0284c7"},
    {"id":"รถไฟฟ้าคันที่ 2","capacity":12,"occupancy":0,"distance_to_pickup":250,
     "heading_to":"อาคารทีปวิชญ์","status":"พร้อมรับคำขอ","stops":[],"extra_delay_min":0,
     "position":"อาคารทีปวิชญ์","target":None,"progress":0.0,"color":"#7c3aed"},
    {"id":"รถไฟฟ้าคันที่ 3","capacity":12,"occupancy":5,"distance_to_pickup":160,
     "heading_to":"คณะพยาบาลศาสตร์","status":"กำลังให้บริการ","stops":[],
     "extra_delay_min":1,"position":"คณะพยาบาลศาสตร์","target":None,"progress":0.0,"color":"#d97706"},
    {"id":"รถไฟฟ้าคันที่ 4","capacity":12,"occupancy":0,"distance_to_pickup":520,
     "heading_to":"คณะวิทยาศาสตร์และเทคโนโลยี","status":"พร้อมรับคำขอ","stops":[],"extra_delay_min":0,
     "position":"คณะวิทยาศาสตร์และเทคโนโลยี","target":None,"progress":0.0,"color":"#059669"},
]

vehicles = deepcopy(INITIAL_VEHICLES)
requests = []
next_request = 1
simulation_running = True
last_tick = time.time()

def plan_best_stops(vehicle, req):
    """
    AI วิเคราะห์รูปแบบการแวะรับ-ส่งที่ดีที่สุดสำหรับรถคันนี้:
    1) รถว่าง -> ไปรับและส่งตรงได้เลย
    2) รถมีผู้โดยสาร/คิวงานอยู่ -> เปรียบเทียบ 2 กลยุทธ์:
       - กลยุทธ์ A (Drop-off First / ส่งคนเดิมก่อน): ส่งผู้โดยสารชุดปัจจุบันให้เสร็จก่อน แล้วค่อยวนไปรับคนใหม่
       - กลยุทธ์ B (Carpool / แวะรับระหว่างทาง): แวะรับคนใหม่ก่อน (หรือแทรกจุดจอด) หากเป็นทางเดียวกันและอ้อมน้อย
    """
    current_stops = deepcopy(vehicle.get("stops", []))
    pickup_task = {"place": req["pickup"], "type": "pickup", "req_id": req["id"], "passengers": req["passengers"]}
    dropoff_task = {"place": req["destination"], "type": "dropoff", "req_id": req["id"], "passengers": req["passengers"]}

    if not current_stops:
        dist_to_pickup = shortest_distance(vehicle["position"], req["pickup"])
        return {
            "strategy": "direct",
            "strategy_label": "รถว่าง — วิ่งตรงไปรับผู้โดยสารทันที",
            "stops": [pickup_task, dropoff_task],
            "dist_to_pickup": round(dist_to_pickup, 1),
            "detour_m": 0.0,
            "extra_delay_min": 0.0,
            "same_direction": True
        }

    base_dist = route_sequence_distance(vehicle["position"], current_stops)
    stops_after_dropoff = current_stops + [pickup_task, dropoff_task]
    wait_dist_A = route_sequence_distance(vehicle["position"], current_stops + [pickup_task])

    best_carpool = None
    for insert_idx in range(len(current_stops)):
        candidate_stops = current_stops[:insert_idx] + [pickup_task] + current_stops[insert_idx:] + [dropoff_task]
        sim_occ = vehicle["occupancy"]
        pending_pickups = sum(s["passengers"] for s in current_stops if s["type"] == "pickup")
        onboard_now = max(0, sim_occ - pending_pickups)
        valid_cap = True
        for s in candidate_stops:
            if s["type"] == "pickup":
                onboard_now += s["passengers"]
            else:
                onboard_now = max(0, onboard_now - s["passengers"])
            if onboard_now > vehicle["capacity"]:
                valid_cap = False
                break
        if not valid_cap:
            continue

        last_old_idx = max(i for i, s in enumerate(candidate_stops) if s["req_id"] != req["id"])
        new_dist_for_old = route_sequence_distance(vehicle["position"], candidate_stops[:last_old_idx + 1])
        detour_for_old = max(0.0, new_dist_for_old - base_dist)
        delay_for_old = estimate_minutes(detour_for_old)
        wait_dist_B = route_sequence_distance(vehicle["position"], candidate_stops[:insert_idx + 1])

        if detour_for_old <= MAX_ACCEPTABLE_DETOUR_M and delay_for_old <= MAX_EXTRA_DELAY_MIN:
            if best_carpool is None or detour_for_old < best_carpool["detour_m"]:
                best_carpool = {
                    "strategy": "carpool",
                    "strategy_label": f"ทางเดียวกัน — แวะรับระหว่างทาง (อ้อมเพิ่ม {round(detour_for_old)} ม.)",
                    "stops": candidate_stops,
                    "dist_to_pickup": round(wait_dist_B, 1),
                    "detour_m": round(detour_for_old, 1),
                    "extra_delay_min": round(delay_for_old, 1),
                    "same_direction": True
                }

    if best_carpool and best_carpool["detour_m"] <= 550:
        return best_carpool

    return {
        "strategy": "dropoff_first",
        "strategy_label": "คนละเส้นทาง — ส่งผู้โดยสารบนรถให้เสร็จก่อน แล้วค่อยวนกลับมารับ",
        "stops": stops_after_dropoff,
        "dist_to_pickup": round(wait_dist_A, 1),
        "detour_m": 0.0,
        "extra_delay_min": 0.0,
        "same_direction": False
    }

def evaluate_vehicle(vehicle, req):
    free = vehicle["capacity"] - vehicle["occupancy"]
    needed = req["passengers"]

    if vehicle["status"] in {"ขัดข้อง", "ไม่พร้อมให้บริการ"}:
        return None, f"ขั้นที่ 1 (ความพร้อมรถ): ไม่ผ่าน — รถ{vehicle['status']}"
    if free < needed:
        return None, f"ขั้นที่ 2 (ความจุที่นั่ง): ไม่ผ่าน — ว่าง {free} ที่ แต่ต้องการ {needed} ที่"

    plan = plan_best_stops(vehicle, req)
    distance = plan["dist_to_pickup"]
    detour = plan["detour_m"]
    delay = plan["extra_delay_min"]

    if detour > MAX_ACCEPTABLE_DETOUR_M:
        return None, f"ขั้นที่ 3 (เกณฑ์ระยะอ้อม): ไม่ผ่าน — ระยะเบี่ยงเบน {detour} ม. เกิน {MAX_ACCEPTABLE_DETOUR_M} ม."
    if delay > MAX_EXTRA_DELAY_MIN:
        return None, f"ขั้นที่ 3 (เกณฑ์เวลาล่าช้า): ไม่ผ่าน — ผู้โดยสารเดิมล่าช้า {delay} นาที เกิน {MAX_EXTRA_DELAY_MIN} นาที"

    # คำนวณคะแนน AI แยกรายขั้นตอน
    distance_score = round(max(0, 35 - distance / 50), 2)
    detour_score = round(max(0, 25 - detour / 40), 2)
    strategy_bonus = 20 if plan["strategy"] in {"direct", "carpool"} else 5
    spare_seats_after = max(0, free - needed)
    spare_score = round(min(10, spare_seats_after * 2), 2)
    wait = estimate_minutes(distance)
    wait_score = round(max(0, 15 - wait * 2), 2)
    penalty = round(delay * 2.5, 2)

    score = round(distance_score + detour_score + strategy_bonus + spare_score + wait_score - penalty, 2)
    formula_text = f"{distance_score} + {detour_score} + {strategy_bonus} + {spare_score} + {wait_score} - {penalty} = {score}"

    return {
        "score": score,
        "wait_min": round(wait, 1),
        "free_seats": free,
        "spare_seats_after": spare_seats_after,
        "plan": plan,
        "formula_text": formula_text,
        "score_breakdown": {
            "distance_score": distance_score,
            "detour_score": detour_score,
            "strategy_bonus": strategy_bonus,
            "spare_score": spare_score,
            "wait_score": wait_score,
            "penalty": penalty
        },
        "reasons": [
            f"ขั้นที่ 1-2 ผ่านเกณฑ์: รถพร้อมใช้งาน, ที่นั่งว่าง {free} ที่ (เหลือ {spare_seats_after} ที่หลังรับ)",
            f"ขั้นที่ 3 จัดเส้นทาง ({plan['strategy']}): {plan['strategy_label']}",
            f"ขั้นที่ 4.1 คะแนนระยะทางถึงจุดรับ ({distance} ม.): +{distance_score} / 35 คะแนน",
            f"ขั้นที่ 4.2 คะแนนระยะอ้อม ({detour} ม.): +{detour_score} / 25 คะแนน",
            f"ขั้นที่ 4.3 โบนัสกลยุทธ์ ({plan['strategy']}): +{strategy_bonus} / 20 คะแนน",
            f"ขั้นที่ 4.4 คะแนนที่นั่งเหลือ ({spare_seats_after} ที่): +{spare_score} / 10 คะแนน",
            f"ขั้นที่ 4.5 คะแนนเวลารอ (~{round(wait,1)} นาที): +{wait_score} / 15 คะแนน",
            f"ขั้นที่ 4.6 หักคะแนนผลกระทบผู้โดยสารเดิม (+{delay} นาที): -{penalty} คะแนน"
        ]
    }, "ผ่านเงื่อนไข"

def choose_vehicle(req):
    candidates, evaluations = [], []
    for v in vehicles:
        detail, reason = evaluate_vehicle(v, req)
        evaluations.append({
            "vehicle": v["id"],
            "eligible": detail is not None,
            "reason": reason,
            "score": detail["score"] if detail else None,
            "details": detail
        })
        if detail:
            candidates.append((detail["score"], -detail["plan"]["dist_to_pickup"], v, detail))

    evaluations.sort(key=lambda e: (e["eligible"], e["score"] if e["score"] is not None else -999), reverse=True)
    req["evaluations"] = evaluations

    if not candidates:
        req.update(
            status="กำลังรอรถ",
            assigned_vehicle=None,
            score=0.0,
            estimated_wait_min=QUEUE_WAIT_ESTIMATE_MIN,
            reason="ไม่มีรถว่างหรือผ่านเงื่อนไข จึงจัดคำขอเข้าคิวรอรถว่าง"
        )
        return

    candidates.sort(key=lambda x: (x[0], x[1]), reverse=True)
    score, _, chosen, detail = candidates[0]
    plan = detail["plan"]

    chosen["occupancy"] += req["passengers"]
    chosen["stops"] = plan["stops"]
    chosen["extra_delay_min"] = plan["extra_delay_min"]

    next_stop = chosen["stops"][0]
    chosen["target"] = next_stop["place"]
    chosen["heading_to"] = chosen["stops"][-1]["place"]
    chosen["status"] = "กำลังไปรับผู้โดยสาร" if next_stop["type"] == "pickup" else "กำลังส่งผู้โดยสาร"
    chosen["progress"] = 0.95 if chosen["position"] == chosen["target"] else 0.0

    route_names = [s["place"] + (" (รับ)" if s["type"] == "pickup" else " (ส่ง)") for s in chosen["stops"]]
    req.update(
        status="รับคำขอแล้ว",
        assigned_vehicle=chosen["id"],
        score=score,
        winning_detail=detail,
        estimated_wait_min=round(estimate_minutes(plan["dist_to_pickup"]), 1),
        reason=f"เลือก {chosen['id']} (คะแนนรวม {score:.2f} | สูตร: {detail['formula_text']}) | ลำดับเส้นทาง: {' → '.join(route_names)}",
        vehicle_distance_to_pickup_m=plan["dist_to_pickup"],
        seats_after_assignment=chosen["capacity"] - chosen["occupancy"],
        route=[s["place"] for s in chosen["stops"]]
    )

def create_and_process_request(pickup, destination, passengers, scenario_title=None):
    global next_request
    label_id = f"สถานการณ์ {next_request}" if scenario_title else f"คำขอ {next_request}"
    req = {
        "id": label_id,
        "scenario_title": scenario_title,
        "request_time": next_request,
        "pickup": pickup,
        "destination": destination,
        "passengers": passengers,
        "detour_m": round(shortest_distance(pickup, destination) * 0.35, 1),
        "status": "กำลังพิจารณา",
        "priority": 1,
        "accessibility_required": False
    }
    next_request += 1
    choose_vehicle(req)
    requests.append(req)
    return req

def state_snapshot():
    return {
        "vehicles": vehicles,
        "requests": requests,
        "locations": LOCATIONS,
        "scenarios": SCENARIOS,
        "running": simulation_running,
        "stats": {
            "vehicle_count": len(vehicles),
            "available": sum(v["status"] == "พร้อมรับคำขอ" for v in vehicles),
            "serving": sum(v["status"] not in {"พร้อมรับคำขอ", "ขัดข้อง"} for v in vehicles),
            "passengers": sum(v["occupancy"] for v in vehicles),
            "requests": len(requests),
            "completed": sum(r["status"] == "เสร็จสิ้น" for r in requests),
            "waiting": sum(r["status"] == "กำลังรอรถ" for r in requests)
        }
    }

@app.get("/")
def index():
    return render_template_string(HTML, locations=list(LOCATIONS.keys()), scenarios=SCENARIOS)

@app.get("/api/state")
def api_state():
    with LOCK:
        return jsonify(state_snapshot())

@app.post("/api/request")
def add_request():
    data = request.get_json(force=True)
    pickup, destination = data.get("pickup"), data.get("destination")
    passengers = int(data.get("passengers", 1))
    if pickup not in LOCATIONS or destination not in LOCATIONS:
        return jsonify(error="กรุณาเลือกจุดรับและจุดหมายจากรายการ"), 400
    if pickup == destination:
        return jsonify(error="จุดรับและจุดหมายต้องไม่เป็นจุดเดียวกัน"), 400
    if passengers < 1 or passengers > 8:
        return jsonify(error="จำนวนผู้โดยสารต้องอยู่ระหว่าง 1-8 คน"), 400
    with LOCK:
        req = create_and_process_request(pickup, destination, passengers)
        return jsonify({"request": req, "state": state_snapshot()})

@app.post("/api/scenarios/run")
def run_scenarios():
    global vehicles, requests, next_request, simulation_running
    data = request.get_json(silent=True) or {}
    scenario_id = data.get("scenario_id")
    reset_first = data.get("reset", scenario_id is None)

    with LOCK:
        if reset_first:
            vehicles = deepcopy(INITIAL_VEHICLES)
            requests = []
            next_request = 1
            simulation_running = False

        if scenario_id is not None:
            sc = next((s for s in SCENARIOS if s["id"] == int(scenario_id)), None)
            if not sc:
                return jsonify(error="ไม่พบสถานการณ์ที่เลือก"), 404
            req = create_and_process_request(sc["pickup"], sc["destination"], sc["passengers"], sc["title"])
            return jsonify({"results": [req], "state": state_snapshot()})

        results = []
        for sc in SCENARIOS:
            req = create_and_process_request(sc["pickup"], sc["destination"], sc["passengers"], sc["title"])
            results.append(req)
        return jsonify({"results": results, "state": state_snapshot()})

@app.post("/api/toggle")
def toggle():
    global simulation_running
    with LOCK:
        simulation_running = not simulation_running
        return jsonify(running=simulation_running)

@app.post("/api/reset")
def reset():
    global vehicles, requests, next_request, simulation_running
    with LOCK:
        vehicles = deepcopy(INITIAL_VEHICLES)
        requests = []
        next_request = 1
        simulation_running = True
        return jsonify(state_snapshot())

def simulation_loop():
    global last_tick
    while True:
        time.sleep(0.12)
        with LOCK:
            now = time.time()
            dt = min(now - last_tick, 0.5)
            last_tick = now
            if not simulation_running:
                continue
            for v in vehicles:
                if not v.get("target"):
                    continue
                target = v["target"]
                distance = max(80, road_distance(v["position"], target))
                v["progress"] += dt / max(1.5, distance / 350)

                if v["progress"] >= 1:
                    v["position"] = target
                    v["progress"] = 0.0

                    if v.get("stops"):
                        done_stop = v["stops"].pop(0)
                        if done_stop["type"] == "dropoff":
                            v["occupancy"] = max(0, v["occupancy"] - done_stop["passengers"])
                            linked = next((r for r in requests if r["id"] == done_stop["req_id"]), None)
                            if linked:
                                linked["status"] = "เสร็จสิ้น"

                    if v.get("stops"):
                        next_stop = v["stops"][0]
                        v["target"] = next_stop["place"]
                        v["heading_to"] = v["stops"][-1]["place"]
                        v["status"] = "กำลังไปรับผู้โดยสาร" if next_stop["type"] == "pickup" else "กำลังส่งผู้โดยสาร"
                    else:
                        v["target"] = None
                        v["status"] = "พร้อมรับคำขอ"
                        v["occupancy"] = 0
                        v["extra_delay_min"] = 0
                        v["distance_to_pickup"] = 200
                        v["heading_to"] = v["position"]

threading.Thread(target=simulation_loop, daemon=True).start()

HTML = r"""
<!doctype html>
<html lang="th"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>PSRU SMART RIDE | ระบบจำลองเสมือน</title>
<style>
:root{
  --bg:#f4faf6;
  --panel:#ffffff;
  --panel2:#eef7f1;
  --line:#d5e7dc;
  --text:#132a1e;
  --muted:#567363;
  --green:#16a34a;
  --green-dark:#15803d;
  --green-soft:#dcfce7;
  --amber:#d97706;
  --red:#dc2626;
}
*{box-sizing:border-box}
body{
  margin:0;
  background:radial-gradient(circle at 18% 0%,#e2f5e9,var(--bg) 52%);
  color:var(--text);
  font-family:Tahoma,Arial,sans-serif;
}
header{
  padding:20px 26px;
  background:#ffffff;
  border-bottom:1px solid var(--line);
  display:flex;
  justify-content:space-between;
  align-items:center;
  gap:12px;
  flex-wrap:wrap;
  box-shadow:0 2px 10px rgba(20,83,45,0.04);
}
h1{font-size:22px;margin:0;color:var(--green-dark)}
header p{margin:6px 0 0;color:var(--muted);font-size:13px}
.pill{
  border:1px solid #86efac;
  background:var(--green-soft);
  border-radius:30px;
  padding:8px 14px;
  color:var(--green-dark);
  font-weight:bold;
  font-size:12px;
}
main{max-width:1540px;margin:auto;padding:20px;display:grid;gap:16px}
.stats{display:grid;grid-template-columns:repeat(5,1fr);gap:12px}
.panel,.stat{
  background:var(--panel);
  border:1px solid var(--line);
  border-radius:15px;
  padding:15px;
  box-shadow:0 6px 20px rgba(20,83,45,0.05);
}
.stat{border-top:4px solid var(--green)}
.stat small{color:var(--muted);font-weight:bold}
.stat strong{display:block;font-size:27px;margin-top:7px;color:var(--text)}
.layout{display:grid;grid-template-columns:minmax(0,1.65fr) minmax(320px,.85fr);gap:16px}
.panel h2{font-size:16px;margin:0 0 13px;color:var(--green-dark)}
.map-wrap{background:#eaf4ee;border:1px solid #bfe0cc;border-radius:12px;overflow:hidden;height:620px}
.map-wrap #campus{width:100%;height:100%;min-height:380px}
.legend{display:flex;gap:14px;flex-wrap:wrap;color:var(--muted);font-size:12px;margin-top:10px}
.dot{display:inline-block;width:9px;height:9px;border-radius:50%;margin-right:5px}
.controls{display:flex;gap:8px;flex-wrap:wrap;margin-top:12px}
button{
  border:0;
  border-radius:9px;
  padding:10px 14px;
  background:var(--green);
  color:#ffffff;
  font-weight:bold;
  cursor:pointer;
  box-shadow:0 2px 6px rgba(22,163,74,0.22);
}
button.secondary{
  background:#e8f4ed;
  color:var(--green-dark);
  border:1px solid #bfe0cc;
  box-shadow:none;
}
button.accent{
  background:#0284c7;
  box-shadow:0 2px 6px rgba(2,132,199,0.25);
}
button:hover{filter:brightness(1.06)}
form{display:grid;gap:10px}
label{font-size:12px;color:var(--muted);font-weight:bold}
select,input{
  width:100%;
  margin-top:5px;
  background:#f8fcfa;
  color:var(--text);
  border:1px solid #bfd8c9;
  border-radius:8px;
  padding:10px;
}
select:focus,input:focus{outline:2px solid #86efac;border-color:var(--green)}
.vehicle-list,.request-list{display:grid;gap:12px}
.vehicle,.request{
  background:#f8fcfa;
  border:1px solid #d5e7dc;
  border-radius:10px;
  padding:14px;
}
.row{display:flex;justify-content:space-between;gap:10px;align-items:center;flex-wrap:wrap}
.muted{color:var(--muted);font-size:12px}
.status{
  font-size:11px;
  padding:4px 9px;
  border-radius:20px;
  background:var(--green-soft);
  color:var(--green-dark);
  font-weight:bold;
}
.score-badge{
  font-size:12px;
  padding:4px 10px;
  border-radius:20px;
  background:#dbeafe;
  color:#1e40af;
  font-weight:bold;
}
.bar{height:6px;background:#dcece2;border-radius:9px;overflow:hidden;margin-top:8px}
.bar span{display:block;height:100%;background:var(--green)}
.ai{
  border-left:4px solid var(--green);
  padding:9px 11px;
  background:#ecfdf3;
  border-radius:6px;
  margin-top:8px;
  font-size:12px;
  color:#14532d;
}
.reject{color:var(--red)}
.queue-tag{font-size:11px;color:#b45309;font-weight:bold;margin-top:5px}
.section-note{font-size:11px;color:var(--muted);line-height:1.5;margin-top:12px}
.scenario-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(260px,1fr));gap:10px;margin-top:12px}
.scenario-card{
  background:#f8fcfa;
  border:1px solid #d5e7dc;
  border-radius:10px;
  padding:10px;
  display:flex;
  flex-direction:column;
  justify-content:space-between;
  gap:8px;
}
.scenario-card b{font-size:12px;color:var(--green-dark)}
.scenario-card p{margin:0;font-size:11px;color:var(--muted);line-height:1.4}
.table-scroll{overflow-x:auto;margin-top:10px}
.score-table{width:100%;border-collapse:collapse;font-size:12px;min-width:860px;background:#ffffff}
.score-table th,.score-table td{border:1px solid #d5e7dc;padding:7px 8px;text-align:center}
.score-table th:first-child,.score-table td:first-child,.score-table th:last-child,.score-table td:last-child{text-align:left}
.score-table th{background:#eef7f1;color:var(--green-dark);font-size:11px}
.winner-row{background:#ecfdf3;font-weight:bold}
.step-tag{display:inline-block;background:#f1f5f9;border:1px solid #cbd5e1;border-radius:4px;padding:2px 6px;font-size:11px;color:#334155}
.formula-box{background:#f0fdf4;border:1px dashed #86efac;border-radius:8px;padding:8px 10px;margin-top:8px;font-size:11px;color:#166534}
.detail-btn{margin-top:8px;padding:5px 10px;font-size:11px;background:#eef7f1;color:#15803d;border:1px solid #bbf7d0;border-radius:6px;cursor:pointer;box-shadow:none}
.detail-panel{margin-top:8px;padding:10px;background:#ffffff;border:1px solid #d5e7dc;border-radius:8px;font-size:12px}
@media(max-width:900px){.layout{grid-template-columns:1fr}.stats{grid-template-columns:repeat(2,1fr)}}
@media(max-width:520px){main{padding:12px}.stats{grid-template-columns:1fr 1fr}.stat strong{font-size:22px}header{padding:16px}}
.leaflet-container{background:#e8e3d5;font-family:Tahoma,Arial,sans-serif}
.leaflet-popup-content{font-family:Tahoma,Arial,sans-serif;font-size:13px}
</style><link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css"><script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script></head><body>
<header><div><h1>◈ PSRU SMART RIDE</h1><p>ระบบจำลองการเดินรถรับส่งภายในมหาวิทยาลัยและการตัดสินใจจัดลำดับเส้นทางด้วย AI (แสดงคะแนนแยกทุกขั้นตอน)</p></div><div class="pill">● โหมดจำลอง <span id="runState">กำลังทำงาน</span></div></header>
<main>
<section class="stats">
<div class="stat"><small>รถทั้งหมด</small><strong id="sVehicles">4</strong></div>
<div class="stat"><small>พร้อมให้บริการ</small><strong id="sAvailable">2</strong></div>
<div class="stat"><small>กำลังให้บริการ</small><strong id="sServing">2</strong></div>
<div class="stat"><small>ผู้โดยสารบนรถ</small><strong id="sPassengers">11</strong></div>
<div class="stat"><small>คำขอทั้งหมด</small><strong id="sRequests">0</strong></div>
</section>

<section class="panel">
  <div class="row">
    <h2>🧪 ชุดทดสอบจำลอง 10 สถานการณ์ (AI Route & Step-by-Step Score)</h2>
    <div style="display:flex;gap:8px;flex-wrap:wrap">
      <button class="accent" id="runAllBtn" onclick="runAllScenarios()">▶ รันทั้ง 10 สถานการณ์และคำนวณคะแนน</button>
      <button class="secondary" onclick="toggleSim()">เริ่ม/หยุดรถวิ่งบนแผนที่</button>
      <button class="secondary" onclick="resetSim()">รีเซ็ตระบบ</button>
    </div>
  </div>
  <div class="formula-box">
    <b>เกณฑ์การให้คะแนนแต่ละขั้นตอนของ AI (เต็ม 105 คะแนน):</b>
    ① <b>ระยะทางถึงจุดรับ</b> (เต็ม 35) +
    ② <b>ระยะทางอ้อมเพิ่ม</b> (เต็ม 25) +
    ③ <b>โบนัสกลยุทธ์</b> (20 หรือ 5) +
    ④ <b>ที่นั่งเหลือ</b> (เต็ม 10) +
    ⑤ <b>เวลารอ</b> (เต็ม 15) −
    ⑥ <b>ค่าปรับล่าช้าเดิม</b> (2.5/นาที)
  </div>
  <div class="scenario-grid">
    {% for sc in scenarios %}
    <div class="scenario-card">
      <div>
        <b>{{ sc.title }}</b>
        <p style="margin-top:4px">{{ sc.pickup }} → {{ sc.destination }} ({{ sc.passengers }} คน)</p>
        <p style="margin-top:2px">{{ sc.description }}</p>
      </div>
      <button class="secondary" style="padding:6px 10px;font-size:11px" onclick="runSingleScenario({{ sc.id }})">ทดสอบสถานการณ์ที่ {{ sc.id }}</button>
    </div>
    {% endfor %}
  </div>
</section>

<div class="layout">
<section class="panel"><div class="row"><h2>แผนที่จำลองมหาวิทยาลัย · การเคลื่อนที่ของรถ</h2><span class="status">อาคารจริง · OpenStreetMap</span></div>
<div class="map-wrap"><div id="campus" aria-label="แผนที่วิทยาเขตทะเลแก้ว"></div></div>
<div class="legend"><span><i class="dot" style="background:#0284c7"></i>รถคันที่ 1</span><span><i class="dot" style="background:#7c3aed"></i>รถคันที่ 2</span><span><i class="dot" style="background:#d97706"></i>รถคันที่ 3</span><span><i class="dot" style="background:#059669"></i>รถคันที่ 4</span><span>ป้ายเขียว = จุดรับ · ป้ายแดง = จุดส่ง · เส้นประ = เส้นทาง OSRM</span></div>
<div class="controls"><button id="pauseBtn" onclick="toggleSim()">หยุดการเคลื่อนที่</button><button class="secondary" onclick="resetSim()">รีเซ็ตการจำลอง</button><button class="secondary" onclick="centerCampus()">กลับสู่มุมมองมหาวิทยาลัย</button></div>
<p class="section-note">หมายเหตุ: พิกัดสถานที่อ้างอิงแผนที่ออนไลน์; จุดรับ–ส่งเลือกจากอาคาร/สถานที่ที่มีพิกัดอ้างอิง; เส้นทางและระยะทางเรียกจาก OSRM/ถนน OpenStreetMap เมื่อเชื่อมต่ออินเทอร์เน็ต หากบริการเส้นทางไม่ตอบสนอง ระบบใช้ค่าประมาณจากพิกัดแทน และตำแหน่งรถยังเป็นการจำลอง ไม่ใช่ GPS รถจริง</p>
</section>
<aside class="panel"><h2>＋ ทดลองเพิ่มคำขอผู้โดยสาร</h2>
<form id="requestForm"><div><label>จุดรับผู้โดยสาร (เลือกอาคาร/สถานที่จริง)</label><select id="pickup">{% for x in locations %}<option>{{x}}</option>{% endfor %}</select></div>
<div><label>จุดส่งผู้โดยสาร (เลือกอาคาร/สถานที่จริง)</label><select id="destination">{% for x in locations %}<option>{{x}}</option>{% endfor %}</select></div>
<div><label>จำนวนผู้โดยสาร</label><input id="passengers" type="number" min="1" max="8" value="1"></div>
<button type="submit">วิเคราะห์และจัดเส้นทางด้วย AI</button></form><div id="decisionResult"></div>
<hr style="border:0;border-top:1px solid var(--line);margin:18px 0"><h2>สถานะรถไฟฟ้า</h2><div class="vehicle-list" id="vehicleList"></div></aside>
</div>

<section class="panel"><div class="row"><h2>📊 ประวัติคำขอและผลคะแนน AI แยกรายขั้นตอน</h2><span class="status">AI จัดลำดับจุดจอดอัจฉริยะ</span></div><div class="request-list" id="requestList"></div></section>
</main>
<script>
let state=null, map=null, stopMarkers=[], busMarkers={}, routeLayers=[], roadCache={}, hasFitted=false, isDrawing=false;
let lastRequestHash = '', openDetails = new Set();
const $=id=>document.getElementById(id);
function esc(s){return String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));}

// ใช้ Event Delegation จับการคลิกปุ่มดูรายละเอียด (ไม่พังเมื่อ DOM อัปเดต)
document.addEventListener('click', function(e){
  const btn = e.target.closest('[data-toggle-detail]');
  if(!btn) return;
  const reqId = btn.getAttribute('data-toggle-detail');
  if(openDetails.has(reqId)) openDetails.delete(reqId);
  else openDetails.add(reqId);
  lastRequestHash = '';
  renderRequestsOnly();
});

function initMap(){
 if(map)return;
 map=L.map('campus').setView([16.8280,100.2115],16);
 L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png',{maxZoom:20,attribution:'&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'}).addTo(map);
}
function centerCampus(){
 if(!map||!state)return;
 const bounds=Object.values(state.locations).map(p=>[p.lat,p.lon]);
 if(bounds.length)map.fitBounds(bounds,{padding:[35,35]});
}
function iconFor(color,label){return L.divIcon({className:'',html:`<div style="width:30px;height:30px;border-radius:50%;background:${color};border:3px solid #ffffff;color:#ffffff;font-weight:bold;display:flex;align-items:center;justify-content:center;box-shadow:0 2px 8px rgba(0,0,0,0.35)">${label}</div>`,iconSize:[30,30],iconAnchor:[15,15]});}
function stopPinIcon(type){
 const isPickup=type==='pickup';
 const bg=isPickup?'#16a34a':'#dc2626';
 const text=isPickup?'รับ':'ส่ง';
 return L.divIcon({className:'',html:`<div style="padding:3px 8px;border-radius:12px;background:${bg};border:2px solid #ffffff;color:#ffffff;font-size:11px;font-weight:bold;white-space:nowrap;box-shadow:0 2px 8px rgba(0,0,0,0.3)">${text}</div>`,iconSize:[36,24],iconAnchor:[18,12]});
}
function pointAlong(coords,t){
 if(!coords||coords.length<2)return coords?.[0]||null;
 const lengths=[];let total=0;
 for(let i=1;i<coords.length;i++){const a=coords[i-1],b=coords[i];const d=Math.hypot((b[0]-a[0])*111000,(b[1]-a[1])*105000);lengths.push(d);total+=d;}
 let remain=Math.max(0,Math.min(1,t))*total;
 for(let i=0;i<lengths.length;i++){
  if(remain<=lengths[i]||i===lengths.length-1){const f=lengths[i]?remain/lengths[i]:0;return [coords[i][0]+(coords[i+1][0]-coords[i][0])*f,coords[i][1]+(coords[i+1][1]-coords[i][1])*f];}
  remain-=lengths[i];
 }
 return coords[coords.length-1];
}
async function getRoadGeometry(a,b){
 const key=[a,b].sort().join("|");if(roadCache[key])return roadCache[key];
 const p=state.locations[a],q=state.locations[b];
 const url=`https://router.project-osrm.org/route/v1/driving/${p.lon},${p.lat};${q.lon},${q.lat}?overview=full&geometries=geojson&steps=false`;
 try{const r=await fetch(url);const d=await r.json();if(d.code==='Ok'&&d.routes?.length){roadCache[key]={coords:d.routes[0].geometry.coordinates.map(c=>[c[1],c[0]]),distance:d.routes[0].distance};return roadCache[key];}}catch(e){}
 roadCache[key]={coords:[[p.lat,p.lon],[q.lat,q.lon]],distance:null};return roadCache[key];
}
async function drawMap(){
 if(isDrawing)return;
 isDrawing=true;
 try{
  initMap();
  if(!hasFitted){centerCampus();hasFitted=true;}
  stopMarkers.forEach(m=>map.removeLayer(m));stopMarkers=[];
  const activeStops=new Map();
  (state.requests||[]).forEach(r=>{
   if(r.status!=='เสร็จสิ้น'){
    if(r.pickup)activeStops.set(r.pickup+'|pickup',{place:r.pickup,type:'pickup',reqId:r.id});
    if(r.destination)activeStops.set(r.destination+'|dropoff',{place:r.destination,type:'dropoff',reqId:r.id});
   }
  });
  activeStops.forEach(st=>{
   const loc=state.locations[st.place];if(!loc)return;
   const offset=st.type==='pickup'?-0.00006:0.00006;
   const label=st.type==='pickup'?'จุดรับผู้โดยสาร':'จุดส่งผู้โดยสาร';
   stopMarkers.push(L.marker([loc.lat+offset,loc.lon+offset],{icon:stopPinIcon(st.type),zIndexOffset:800})
    .addTo(map)
    .bindPopup(`<b>${label}: ${esc(st.place)}</b><br><small>${esc(st.reqId)}</small>`));
  });
  const busDrawData=[];
  for(let i=0;i<state.vehicles.length;i++){
   const v=state.vehicles[i],p=state.locations[v.position];if(!p)continue;
   let lat=p.lat,lon=p.lon,routeCoords=null;
   if(v.target&&state.locations[v.target]){
    const route=await getRoadGeometry(v.position,v.target);
    routeCoords=route.coords;
    const pos=pointAlong(route.coords,v.progress||0);if(pos){lat=pos[0];lon=pos[1];}
   }
   busDrawData.push({v,i,lat,lon,routeCoords});
  }
  Object.values(busMarkers).forEach(m=>map.removeLayer(m));busMarkers={};
  routeLayers.forEach(l=>map.removeLayer(l));routeLayers=[];
  busDrawData.forEach(({v,i,lat,lon,routeCoords})=>{
   if(routeCoords)routeLayers.push(L.polyline(routeCoords,{color:v.color,weight:5,opacity:.85,dashArray:'8 8'}).addTo(map));
   busMarkers[v.id]=L.marker([lat,lon],{icon:iconFor(v.color,String(i+1)),zIndexOffset:1000})
    .addTo(map)
    .bindPopup(`<b>${esc(v.id)}</b><br>${esc(v.status)}<br>ตำแหน่ง: ${esc(v.position)}`);
  });
 }finally{isDrawing=false;}
}

function renderRequestsOnly(){
 if(!state)return;
 const currentHash = JSON.stringify(state.requests.map(r => ({id: r.id, status: r.status}))) + '|' + Array.from(openDetails).join(',');
 if(currentHash === lastRequestHash) return;
 lastRequestHash = currentHash;

 $('requestList').innerHTML=state.requests.map(r=>{
  const titleText = r.scenario_title ? esc(r.scenario_title) : `${esc(r.id)} · ${esc(r.pickup)} → ${esc(r.destination)}`;
  const scoreBadge = r.assigned_vehicle ? `<span class="score-badge">รถที่เลือก: ${esc(r.assigned_vehicle)} (${r.score} คะแนน)</span>` : `<span class="score-badge" style="background:#fee2e2;color:#991b1b">เข้าคิวรอรถ (0 คะแนน)</span>`;
  const isExpanded = openDetails.has(r.id);

  const tableRows = (r.evaluations||[]).map(e=>{
    const isWinner = e.vehicle === r.assigned_vehicle;
    if(!e.eligible){
      return `<tr>
        <td>${esc(e.vehicle)}</td>
        <td colspan="7" class="reject" style="text-align:left">❌ ${esc(e.reason)}</td>
        <td class="reject">ไม่ผ่านเกณฑ์</td>
      </tr>`;
    }
    const plan = e.details?.plan || {};
    const sb = e.details?.score_breakdown || {};
    return `<tr class="${isWinner?'winner-row':''}">
      <td>${esc(e.vehicle)} ${isWinner?'★':''}</td>
      <td>+${sb.distance_score ?? 0}<br><span class="muted">(${plan.dist_to_pickup} ม.)</span></td>
      <td>+${sb.detour_score ?? 0}<br><span class="muted">(${plan.detour_m} ม.)</span></td>
      <td>+${sb.strategy_bonus ?? 0}<br><span class="muted">(${esc(plan.strategy||'')})</span></td>
      <td>+${sb.spare_score ?? 0}<br><span class="muted">(เหลือ ${e.details.spare_seats_after} ที่)</span></td>
      <td>+${sb.wait_score ?? 0}<br><span class="muted">(~${e.details.wait_min} น.)</span></td>
      <td style="color:${sb.penalty>0?'#dc2626':'inherit'}">-${sb.penalty ?? 0}<br><span class="muted">(+${plan.extra_delay_min} น.)</span></td>
      <td><b>${e.score}</b></td>
      <td style="text-align:left"><span class="step-tag">${esc(e.details.formula_text||'')}</span><br><span class="muted">${esc(plan.strategy_label||'')}</span></td>
    </tr>`;
  }).join('');

  const stepDetailsHtml = isExpanded ? `<div class="detail-panel">
    <b>รายละเอียดการคำนวณทีละขั้นตอนของรถทุกคัน:</b>
    ${(r.evaluations||[]).map(e=>{
      if(!e.eligible) return `<div class="reject" style="margin-top:6px">• <b>${esc(e.vehicle)}</b>: ${esc(e.reason)}</div>`;
      return `<div style="margin-top:8px;padding-top:6px;border-top:1px dashed #d5e7dc">
        <b>• ${esc(e.vehicle)} (รวม ${e.score} คะแนน)</b>
        <ul style="margin:4px 0 0;padding-left:20px;color:#334155">${(e.details.reasons||[]).map(line=>`<li>${esc(line)}</li>`).join('')}</ul>
      </div>`;
    }).join('')}
  </div>` : '';

  return `<div class="request">
    <div class="row">
      <b>${titleText}</b>
      <div style="display:flex;gap:6px;align-items:center">${scoreBadge}<span class="status">${esc(r.status)}</span></div>
    </div>
    <div class="muted" style="margin-top:4px">เส้นทางคำขอ: <b>${esc(r.pickup)}</b> → <b>${esc(r.destination)}</b> · ผู้โดยสาร ${r.passengers} คน · เวลารอประมาณ ${r.estimated_wait_min??'-'} นาที</div>
    <div class="ai">ผลการตัดสินใจของ AI: ${esc(r.reason||'รอการประมวลผล')}</div>
    <div class="table-scroll">
      <table class="score-table">
        <thead>
          <tr>
            <th>รถไฟฟ้า</th>
            <th>① ระยะทาง<br>(เต็ม 35)</th>
            <th>② ระยะอ้อม<br>(เต็ม 25)</th>
            <th>③ กลยุทธ์<br>(เต็ม 20)</th>
            <th>④ ที่นั่งเหลือ<br>(เต็ม 10)</th>
            <th>⑤ เวลารอ<br>(เต็ม 15)</th>
            <th>⑥ หักล่าช้า<br>(-2.5/น.)</th>
            <th>คะแนนรวม</th>
            <th>สมการคะแนน & แผนการวิ่ง</th>
          </tr>
        </thead>
        <tbody>${tableRows}</tbody>
      </table>
    </div>
    <button type="button" class="detail-btn" data-toggle-detail="${esc(r.id)}">
      ${isExpanded ? '▼ ซ่อนคำอธิบายเหตุผลรายขั้นตอน' : '▶ ดูคำอธิบายเหตุผลรายขั้นตอนของรถทุกคัน'}
    </button>
    ${stepDetailsHtml}
  </div>`;
 }).join('');
}

function render(){
 if(!state)return;
 const s=state.stats;
 $('sVehicles').textContent=s.vehicle_count;$('sAvailable').textContent=s.available;
 $('sServing').textContent=s.serving;$('sPassengers').textContent=s.passengers;
 $('sRequests').textContent=s.requests;$('runState').textContent=state.running?'กำลังทำงาน':'หยุดชั่วคราว (ดูผลลัพธ์)';
 $('pauseBtn').textContent=state.running?'หยุดการเคลื่อนที่':'เริ่มการเคลื่อนที่';
 $('vehicleList').innerHTML=state.vehicles.map(v=>{
  const pct=Math.min(100,v.occupancy/v.capacity*100);
  const queueText=(v.stops&&v.stops.length)?`<div class="queue-tag">คิวเส้นทาง: ${v.stops.map(st=>esc(st.place)+(st.type==='pickup'?' (รับ)':' (ส่ง)')).join(' → ')}</div>`:'';
  return `<div class="vehicle"><div class="row"><b>${esc(v.id)}</b><span class="status">${esc(v.status)}</span></div>
  <div class="muted">ผู้โดยสาร ${v.occupancy}/${v.capacity} คน · ตำแหน่ง ${esc(v.position)}${v.target?' → '+esc(v.target):''}</div>
  ${queueText}
  <div class="bar"><span style="width:${pct}%;background:${v.color}"></span></div></div>`;
 }).join('');

 renderRequestsOnly();
 drawMap();
}

async function refresh(){try{const r=await fetch('/api/state');state=await r.json();render()}catch(e){}}
async function toggleSim(){await fetch('/api/toggle',{method:'POST'});refresh()}
async function resetSim(){await fetch('/api/reset',{method:'POST'});$('decisionResult').innerHTML='';openDetails.clear();lastRequestHash='';refresh()}
async function runAllScenarios(){
  const btn=$('runAllBtn');
  btn.disabled=true;btn.textContent='⏳ กำลังคำนวณเส้นทาง OSRM ทั้ง 10 สถานการณ์...';
  try{
    const r=await fetch('/api/scenarios/run',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({reset:true})});
    const data=await r.json();
    state=data.state;openDetails.clear();lastRequestHash='';render();
    $('requestList').scrollIntoView({behavior:'smooth'});
  }finally{
    btn.disabled=false;btn.textContent='▶ รันทั้ง 10 สถานการณ์และคำนวณคะแนน';
  }
}
async function runSingleScenario(id){
  const r=await fetch('/api/scenarios/run',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({scenario_id:id,reset:false})});
  const data=await r.json();
  state=data.state;lastRequestHash='';render();
}
$('requestForm').addEventListener('submit',async e=>{
 e.preventDefault();const payload={pickup:$('pickup').value,destination:$('destination').value,passengers:Number($('passengers').value)};
 const box=$('decisionResult');box.innerHTML='<p class="muted">ระบบ AI กำลังวิเคราะห์เส้นทางและประเมินรถทุกคัน...</p>';
 try{const r=await fetch('/api/request',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
 const data=await r.json();if(!r.ok)throw new Error(data.error);
 state=data.state;lastRequestHash='';render();const q=data.request;
 const stepsHtml = q.winning_detail ? `<ul style="margin:6px 0 0;padding-left:18px;font-size:11px">${q.winning_detail.reasons.map(x=>`<li>${esc(x)}</li>`).join('')}</ul>` : '';
 box.innerHTML=`<div class="ai"><b>ผลการตัดสินใจ: ${esc(q.status)}</b><br>${esc(q.assigned_vehicle||'ยังไม่มีรถ — เข้าคิว')}<br>${esc(q.reason)}${stepsHtml}</div>`;
 }catch(err){box.innerHTML=`<p class="reject">${esc(err.message)}</p>`}
});
refresh();setInterval(refresh,800);
</script></body></html>
"""

import os
if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=False)
