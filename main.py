import re
import json
import time
import logging
import requests
from typing import Any, Optional

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("encar_final_v2")


# ---------------- ENGINE ----------------

ENGINE_CODE_MAP = {
    "B58": 2998,
    "B58B30S": 2998,
    "B48": 1998,
    "B47": 1995,
    "N55": 2979,
}

_CC_RE = re.compile(r'\b([1-9]\d{3})\b')


def resolve_engine_cc(raw: str) -> int:
    if not raw:
        return 0

    raw = str(raw).upper()

    for k in sorted(ENGINE_CODE_MAP, key=len, reverse=True):
        if k in raw:
            return ENGINE_CODE_MAP[k]

    m = _CC_RE.search(raw)
    return int(m.group(1)) if m else 0


# ---------------- PARSER ----------------

class EncarFinalParserV2:

    def __init__(self):
        self.s = requests.Session()
        self.s.headers.update({
            "User-Agent": "Mozilla/5.0",
            "Accept": "application/json",
            "Referer": "https://www.encar.com/",
        })

    def fetch(self, url: str):
        try:
            r = self.s.get(url, timeout=10)
            log.info(f"{url} -> {r.status_code}")
            if r.status_code == 200:
                return r.json()
        except Exception as e:
            log.warning(e)
        return None

    def extract_id(self, url: str):
        for p in [r'carid=(\d+)', r'/detail/(\d+)', r'/(\d{6,})']:
            m = re.search(p, url)
            if m:
                return m.group(1)
        return None

    def deep(self, obj, key):
        if isinstance(obj, dict):
            if key in obj and obj[key]:
                return obj[key]
            for v in obj.values():
                r = self.deep(v, key)
                if r:
                    return r
        elif isinstance(obj, list):
            for i in obj:
                r = self.deep(i, key)
                if r:
                    return r
        return None

    # ---------------- LEASE ----------------

    def lease(self, car_id):
        url = f"https://api.encar.com/legacy/usedcar/lease/car/succession?carIds={car_id}"
        data = self.fetch(url)

        try:
            if isinstance(data, list) and data:
                car = data[0]
            elif isinstance(data, dict):
                cars = data.get("data") or data.get("list") or []
                if not cars:
                    return 0
                car = cars[0]
            else:
                return 0

            for k in ["price", "leasePrice", "monthlyPrice"]:
                if car.get(k):
                    return int(car[k]) * 10000

        except Exception:
            pass

        return 0

    # ---------------- BRAND FIX (IMPORTANT) ----------------

    def get_brand(self, vehicle, inspection):
        return (
            self.deep(vehicle, "makeName")
            or self.deep(vehicle, "makerName")
            or self.deep(vehicle, "manufacturerName")
            or self.deep(inspection, "makeName")
            or self.deep(inspection, "makerName")
            or self.deep(inspection, "manufacturerName")
            or "N/A"
        )

    # ---------------- MAIN ----------------

    def parse(self, url):
        car_id = self.extract_id(url)
        if not car_id:
            return {"error": "bad url"}

        inspection = self.fetch(f"https://api.encar.com/v1/readside/inspection/vehicle/{car_id}") or {}
        diagnosis = self.fetch(f"https://api.encar.com/v1/readside/diagnosis/vehicle/{car_id}") or {}
        vehicle = self.fetch(f"https://api.encar.com/v1/readside/vehicle/{car_id}") or {}

        guaranty = self.deep(inspection, "guarantyType")
        is_lease = isinstance(guaranty, dict) and guaranty.get("code") == "2"

        price = self.lease(car_id) if is_lease else 0

        if not price:
            price = self.deep(inspection, "price") or self.deep(vehicle, "price")
            price = int(price) * 10000 if price else -1

        brand = self.get_brand(vehicle, inspection)

        model = self.deep(vehicle, "modelName") or "N/A"
        fuel = self.deep(vehicle, "fuelName") or self.deep(inspection, "fuelName") or "N/A"

        mileage = self.deep(inspection, "mileage") or 0
        try:
            mileage = int(mileage)
        except:
            mileage = 0

        reg = self.deep(inspection, "firstRegistrationDate") or ""
        reg = str(reg).replace("-", "")
        reg = f"{reg[:4]}-{reg[4:6]}" if len(reg) >= 6 else "N/A"

        engine_code = self.deep(inspection, "motorType")
        engine_cc = resolve_engine_cc(engine_code)

        damages = []
        for d in inspection.get("outers", []):
            if d.get("exchange") == "1":
                damages.append({"part": d.get("panelName"), "type": "replace"})
            elif d.get("repair") == "1":
                damages.append({"part": d.get("panelName"), "type": "repair"})

        comment = None
        for i in diagnosis.get("items", []):
            if i.get("name") == "CHECKER_COMMENT":
                comment = i.get("result")

        return {
            "id": car_id,
            "price_krw": price,
            "is_leasing": is_lease,

            "brand": brand,
            "model": model,
            "fuel": fuel,

            "engine_cc": engine_cc,
            "engine_code": engine_code,

            "mileage": mileage,
            "registration": reg,

            "damages": damages,
            "diagnosis_comment": comment,
        }


# ---------------- RUN ----------------

if __name__ == "__main__":
    p = EncarFinalParserV2()
    url = "https://fem.encar.com/cars/detail/41443212"
    print(json.dumps(p.parse(url), indent=2, ensure_ascii=False))