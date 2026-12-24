import pytest
from device import Device

from cyclo_ai.dynamixel import reading
from cyclo_ai.dynamixel.bus import Link
from cyclo_ai.dynamixel.control import Write
from cyclo_ai.dynamixel.registry import Registry, read_value

REG = Registry()


def value(d, i):
    w = i["write"]
    values = {
        "ID": 1,
        "Baud Rate": d.get("Baud Rate"),
        "Protocol Type": d.protocol,
        "Status Return Level": 2,
        "Hybrid Save": 1,
        "Secondary ID": 255,
        "Secondary(Shadow) ID": 255,
    }
    if i["name"] in values:
        return values[i["name"]]
    if i["name"].startswith("External Port Mode "):
        return 1
    if w["kind"] == "indirect-map":
        return d.rows["Torque Enable"]["address"]
    if w.get("values"):
        return 0 if 0 in w["values"] else w["values"][0]
    if w.get("bounds") and not w["bounds"][0] <= 0 <= w["bounds"][1]:
        return w["bounds"][0]
    return 0


@pytest.mark.parametrize("model", REG.models, ids=lambda m: m["catalogId"])
def test_all_table_rows(model):
    d = Device(REG, model, baud=min(map(int, model["bauds"])))
    link = Link(lambda *args: d.connect("mock", *args))
    rows = REG.items[model["catalogId"]]
    keys = [
        i["key"]
        for i in rows
        if i["readStatus"] == "resolved-raw"
        and d.protocol in i.get("protocols", [d.protocol])
        and i.get("minimumFirmware", 0) <= 52
    ]
    for offset in range(0, len(keys), 128):
        batch = keys[offset : offset + 128]
        req = reading.request(REG, "motor1", d.target, {"items": batch})
        result = reading.execute(REG, link, [req], None)
        assert result["outcome"] == "read", result["errors"]
        observed = result["devices"][0]["items"]
        assert set(observed) == set(batch)
        for key, item in observed.items():
            row = req.fields[key]
            assert item["bytes"] == d.read(1, row["address"], row["width"])
    for i in rows:
        if i["access"] == "R" or i["write"]["status"] != "resolved":
            with pytest.raises(ValueError):
                Write(REG, link, d.target, i["key"], 0)
            continue
        result = Write(REG, link, d.target, i["key"], value(d, i)).run()
        assert result["outcome"] == "verified", (i["key"], result.get("error"))
        assert result["closureConfirmed"]
    assert d.opens == d.closes


@pytest.mark.parametrize("size", range(1, 10))
def test_integer_precision(size):
    r = read_value([255] * size, "twos-complement")
    if size > 8:
        assert not r
    elif size <= 6:
        assert r == dict(rawUnsigned=256**size - 1, value=-1)
    else:
        assert r == dict(rawUnsignedDecimal=str(256**size - 1), valueDecimal="-1")


@pytest.mark.parametrize("model", REG.models, ids=lambda m: m["catalogId"])
def test_transitions(model):
    rates = sorted(map(int, model["bauds"]))
    d = Device(REG, model, baud=rates[0])
    link = Link(lambda *args: d.connect("mock", *args))
    t = d.target.copy()
    for key, value in [("ID", 5), ("Baud Rate", model["bauds"][str(rates[1])])]:
        r = Write(REG, link, t, key, value).run()
        assert r["outcome"] == "verified", r.get("error")
        t.update(r["location"])
    assert d.rate == rates[1] and 5 in d.memory and len(d.writes) == 2
    assert d.opens == d.closes


@pytest.mark.parametrize("model", REG.models, ids=lambda m: m["catalogId"])
def test_capability_plans(model):
    from cyclo_ai.dynamixel.workflow import led_plan, profile_plan

    d = Device(REG, model, baud=min(map(int, model["bauds"])))
    m = REG.model(d.target)
    link = Link(lambda *args: d.connect("mock", *args))
    led = m["capabilities"]["led"]
    if led["status"] == "resolved":
        value = (
            dict(red=1, green=2, blue=3)
            if led.get("channels")
            else dict(mask=1)
            if led.get("colorMask")
            else 1
        )
        if value != 1:
            with pytest.raises(ValueError):
                led_plan(m, 1)
        for k, v in led_plan(m, value).items():
            assert Write(REG, link, d.target, k, v).run()["outcome"] == "verified"
    profile = m["capabilities"]["profile"]
    time = dict(mode="time", totalMs=1000, accelerationMs=200)
    velocity = dict(
        mode="velocity", rpm=10, accelerationRpm2=500, maxRpm=20, maxAccelerationRpm2=1000
    )
    with pytest.raises(ValueError):
        profile_plan(m, dict(drive=0, operatingMode=3), time)
    if profile["status"] != "resolved":
        return
    for drive, p in ((4, time), (0, velocity)):
        d.set("Drive Mode", drive)
        changes = profile_plan(m, dict(drive=drive, operatingMode=3), p)
        for key, v in changes.items():
            result = Write(REG, link, d.target, key, v).run()
            assert result["outcome"] == "verified", result.get("error")
    if profile["timeMinimumFirmware"]:
        with pytest.raises(ValueError):
            profile_plan(
                dict(m, observedFirmware=profile["timeMinimumFirmware"] - 1),
                dict(drive=4, operatingMode=3),
                time,
            )


@pytest.mark.parametrize("model", [1070, 1080, 1270, 4121, 9999])
def test_ambiguous_or_unknown(model):
    with pytest.raises(ValueError):
        REG.model(dict(model=model, firmware=52))
