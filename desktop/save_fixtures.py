"""Test helpers for loading worlds written before ecology state was versioned."""
import json


def save_legacy(world,path):
    text,arrays=world.snapshot()
    meta=json.loads(text)
    meta.pop('ecosystem_version',None)
    world.write((json.dumps(meta,ensure_ascii=False),arrays),path)
