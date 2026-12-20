"""低多边形 GLB 生成器：用简单几何体拼出微缩场景，导出 glTF 2.0 二进制（.glb）。

约束（按需求）：
- 单位：米；Y 轴向上；正面朝 -Z；无相机、无灯光节点；模型居中在原点附近
- 轻量：每个场景控制在几千个三角面内，顶点色材质（不依赖贴图）
- 圆角：用小倒角块近似，不做法线级圆角（低多边形风格）
"""
from __future__ import annotations

import json
import math
import struct
from pathlib import Path

Vec3 = tuple[float, float, float]


class MeshBuilder:
    def __init__(self):
        self.positions: list[float] = []
        self.normals: list[float] = []
        self.colors: list[float] = []
        self.indices: list[int] = []

    # -------- 基础图元 --------
    def box(self, center: Vec3, size: Vec3, color: tuple[float, float, float],
            rot_y: float = 0.0, bevel: float = 0.0) -> None:
        cx, cy, cz = center
        sx, sy, sz = size
        if bevel > 0:
            bevel = min(bevel, sx * 0.2, sy * 0.2, sz * 0.2)
        # 主体 + 顶部倒角片（近似圆角）
        self._box(cx, cy, cz, sx, sy, sz, color, rot_y)
        if bevel > 0:
            self._box(cx, cy + sy / 2 - bevel / 2, cz, sx - bevel * 0.2, bevel, sz - bevel * 0.2,
                      tuple(min(1.0, c * 1.06) for c in color), rot_y)

    def cylinder(self, center: Vec3, radius: float, height: float,
                 color: tuple[float, float, float], segments: int = 8) -> None:
        cx, cy, cz = center
        base = len(self.positions) // 3
        for i in range(segments):
            a = 2 * math.pi * i / segments
            x, z = cx + math.cos(a) * radius, cz + math.sin(a) * radius
            self.positions += [x, cy, z]
            self.normals += [math.cos(a), 0.0, math.sin(a)]
            self.colors += list(color)
            x2, z2 = cx + math.cos(a) * radius, cz + math.sin(a) * radius
            self.positions += [x2, cy + height, z2]
            self.normals += [math.cos(a), 0.0, math.sin(a)]
            self.colors += list(color)
        for i in range(segments):
            a0 = base + i * 2
            a1 = base + ((i + 1) % segments) * 2
            self.indices += [a0, a1, a1 + 1, a0, a1 + 1, a0 + 1]

    def plane(self, center: Vec3, size: tuple[float, float], color, rot_y: float = 0.0) -> None:
        cx, cy, cz = center
        w, d = size[0] / 2, size[1] / 2
        pts = [(-w, 0, -d), (w, 0, -d), (w, 0, d), (-w, 0, d)]
        base = len(self.positions) // 3
        cos_r, sin_r = math.cos(rot_y), math.sin(rot_y)
        for px, py, pz in pts:
            x = cx + px * cos_r - pz * sin_r
            z = cz + px * sin_r + pz * cos_r
            self.positions += [x, cy, z]
            self.normals += [0.0, 1.0, 0.0]
            self.colors += list(color)
        self.indices += [base, base + 3, base + 2, base, base + 2, base + 1]

    def _box(self, cx, cy, cz, sx, sy, sz, color, rot_y=0.0) -> None:
        hx, hy, hz = sx / 2, sy / 2, sz / 2
        corners = [(-hx, -hy, -hz), (hx, -hy, -hz), (hx, hy, -hz), (-hx, hy, -hz),
                   (-hx, -hy, hz), (hx, -hy, hz), (hx, hy, hz), (-hx, hy, hz)]
        cos_r, sin_r = math.cos(rot_y), math.sin(rot_y)
        world = []
        for x, y, z in corners:
            wx = cx + x * cos_r - z * sin_r
            wz = cz + x * sin_r + z * cos_r
            world.append((wx, cy + y, wz))
        faces = [
            (0, 1, 2, 3, (0, 0, -1)), (5, 4, 7, 6, (0, 0, 1)),
            (4, 0, 3, 7, (-1, 0, 0)), (1, 5, 6, 2, (1, 0, 0)),
            (3, 2, 6, 7, (0, 1, 0)), (4, 5, 1, 0, (0, -1, 0)),
        ]
        for a, b, c, d, n in faces:
            base = len(self.positions) // 3
            nx, ny, nz = n
            if rot_y:
                nx, nz = nx * cos_r - nz * sin_r, nx * sin_r + nz * cos_r
            for idx in (a, b, c, d):
                self.positions += list(world[idx])
                self.normals += [nx, ny, nz]
                self.colors += list(color)
            self.indices += [base, base + 3, base + 2, base, base + 2, base + 1]

    # -------- 导出 --------
    def build(self, path: str | Path) -> Path:
        path = Path(path)
        pos_bin = b"".join(struct.pack("<3f", *self.positions[i:i + 3])
                           for i in range(0, len(self.positions), 3))
        nrm_bin = b"".join(struct.pack("<3f", *self.normals[i:i + 3])
                           for i in range(0, len(self.normals), 3))
        col_bin = b"".join(struct.pack("<3f", *self.colors[i:i + 3])
                           for i in range(0, len(self.colors), 3))
        if len(self.positions) // 3 > 65535:
            idx_fmt, idx_ct = "<I", 5125
        else:
            idx_fmt, idx_ct = "<H", 5123
        idx_bin = b"".join(struct.pack(idx_fmt, i) for i in self.indices)
        blob = pos_bin + nrm_bin + col_bin + idx_bin

        def view(offset, length, target):
            return {"buffer": 0, "byteOffset": offset, "byteLength": length, "target": target}

        views = [
            view(0, len(pos_bin), 34962),
            view(len(pos_bin), len(nrm_bin), 34962),
            view(len(pos_bin) + len(nrm_bin), len(col_bin), 34962),
            view(len(pos_bin) + len(nrm_bin) + len(col_bin), len(idx_bin), 34963),
        ]
        accessors = [
            {"bufferView": 0, "componentType": 5126, "count": len(self.positions) // 3, "type": "VEC3"},
            {"bufferView": 1, "componentType": 5126, "count": len(self.normals) // 3, "type": "VEC3"},
            {"bufferView": 2, "componentType": 5126, "count": len(self.colors) // 3, "type": "VEC3"},
            {"bufferView": 3, "componentType": idx_ct, "count": len(self.indices), "type": "SCALAR"},
        ]
        accessors[0]["min"] = [min(self.positions[0::3]), min(self.positions[1::3]), min(self.positions[2::3])]
        accessors[0]["max"] = [max(self.positions[0::3]), max(self.positions[1::3]), max(self.positions[2::3])]
        gltf = {
            "asset": {"version": "2.0", "generator": "color_digital_life procedural builder"},
            "scene": 0,
            "scenes": [{"nodes": [0]}],
            "nodes": [{"mesh": 0, "name": "diorama"}],
            "meshes": [{"primitives": [{
                "attributes": {"POSITION": 0, "NORMAL": 1, "COLOR_0": 2},
                "indices": 3, "material": 0,
            }]}],
            "materials": [{"name": "vertex-color", "pbrMetallicRoughness": {
                "baseColorFactor": [1, 1, 1, 1], "metallicFactor": 0.0, "roughnessFactor": 0.9,
                "baseColorTexture": None,
            }, "doubleSided": True}],
            "bufferViews": views,
            "accessors": accessors,
            "buffers": [{"byteLength": len(blob)}],
        }
        gltf["materials"][0]["pbrMetallicRoughness"].pop("baseColorTexture", None)
        json_bin = json.dumps(gltf, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        json_bin += b" " * ((4 - len(json_bin) % 4) % 4)
        blob += b"\x00" * ((4 - len(blob) % 4) % 4)
        total = 12 + 8 + len(json_bin) + 8 + len(blob)
        out = bytearray()
        out += struct.pack("<III", 0x46546C67, 2, total)
        out += struct.pack("<II", len(json_bin), 0x4E4F534A) + json_bin
        out += struct.pack("<II", len(blob), 0x004E4942) + blob
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(bytes(out))
        return path


def _c(hex_color: str) -> tuple[float, float, float]:
    h = hex_color.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))


def _legs(mb, cx, cz, w, d, h, color, leg=0.07):
    for dx in (-1, 1):
        for dz in (-1, 1):
            mb.box((cx + dx * (w / 2 - leg), h / 2, cz + dz * (d / 2 - leg)),
                   (leg, h, leg), color)


def build_home(mb: MeshBuilder) -> None:
    wood = _c("#e8cba8")
    wood_dark = _c("#cdae87")
    cream = _c("#fdf6e9")
    pale = _c("#f3e3cf")
    mb.plane((0, 0, 0), (6.4, 5.0), pale)
    # 墙体（带厚度与顶部横梁）
    mb.box((0, 1.4, -2.56), (6.4, 2.8, 0.14), cream)
    mb.box((-3.27, 1.4, 0), (0.14, 2.8, 5.0), cream)
    mb.box((0, 2.86, -2.5), (6.6, 0.14, 0.2), _c("#efe0cf"))
    mb.box((-3.2, 2.86, 0), (0.2, 0.14, 5.0), _c("#efe0cf"))
    mb.box((0, 0.06, -2.49), (6.4, 0.12, 0.08), _c("#e6d3bd"))
    # 落地窗
    mb.box((-1.5, 1.55, -2.46), (2.1, 1.9, 0.05), _c("#bfe4f2"))
    for off in (-1.05, 0, 1.05):
        mb.box((-1.5 + off, 1.55, -2.43), (0.06, 1.9, 0.06), cream)
    mb.box((-1.5, 0.6, -2.43), (2.1, 0.06, 0.07), cream)
    mb.box((-1.5, 2.5, -2.43), (2.1, 0.06, 0.07), cream)
    # 地毯
    mb.plane((1.0, 0.02, -0.55), (2.4, 1.5), _c("#f6d9cd"))
    # 沙发（底座 + 靠背 + 扶手 + 坐垫）
    mb.box((1.0, 0.18, -1.55), (2.3, 0.3, 0.95), _c("#d9b8dd"))
    mb.box((1.0, 0.62, -1.94), (2.3, 0.65, 0.2), _c("#cfa8d4"))
    mb.box((-0.05, 0.55, -1.55), (0.2, 0.5, 0.95), _c("#cfa8d4"))
    mb.box((2.05, 0.55, -1.55), (0.2, 0.5, 0.95), _c("#cfa8d4"))
    for sx in (0.35, 1.05, 1.75):
        mb.box((sx, 0.4, -1.5), (0.62, 0.12, 0.75), _c("#f0dcef"))
    # 茶几 + 棋盘
    mb.box((1.0, 0.34, -0.5), (1.2, 0.08, 0.75), wood)
    _legs(mb, 1.0, -0.5, 1.2, 0.75, 0.3, wood_dark)
    for i in range(4):
        for j in range(4):
            if (i + j) % 2 == 0:
                mb.box((0.68 + i * 0.14, 0.4, -0.76 + j * 0.14), (0.13, 0.02, 0.13), _c("#7a5a44"))
    # 书架（侧板 + 背板 + 层板）
    sx, sz = -2.8, -1.6
    mb.box((sx, 1.1, sz), (1.0, 2.2, 0.08), _c("#c8a273"))
    for dx in (-0.46, 0.46):
        mb.box((sx + dx, 1.1, sz + 0.55), (0.08, 2.2, 1.1), _c("#d9b98a"))
    for k in range(4):
        mb.box((sx, 0.35 + k * 0.5, sz + 0.55), (0.9, 0.06, 1.05), _c("#b08a63"))
    for k in range(6):
        mb.box((sx - 0.25 + (k % 3) * 0.25, 0.5 + (k // 3) * 0.5, sz + 0.55),
               (0.12, 0.34, 0.5), _c(["#c96f6f", "#6f9ec9", "#c9b06f"][k % 3]))
    # 矮柜
    mb.box((2.35, 0.72, -2.05), (1.3, 1.42, 0.55), _c("#e3c8a2"))
    for dx in (-0.32, 0.32):
        mb.box((2.35 + dx, 0.72, -1.76), (0.56, 1.2, 0.04), _c("#d9b98a"))
        mb.box((2.35 + dx, 0.72, -1.73), (0.05, 0.16, 0.03), _c("#a98455"))
    # 书桌 + 椅
    mb.box((-2.0, 0.74, 0.55), (1.7, 0.08, 0.85), wood)
    _legs(mb, -2.0, 0.55, 1.7, 0.85, 0.7, wood_dark)
    mb.box((-2.3, 0.85, 0.45), (0.55, 0.04, 0.4), _c("#fdf6e9"))
    mb.box((-2.0, 0.44, 1.25), (0.5, 0.06, 0.5), wood)
    mb.box((-2.0, 0.68, 1.47), (0.5, 0.5, 0.06), wood_dark)
    for dx in (-0.2, 0.2):
        for dz in (-0.2, 0.2):
            mb.box((-2.0 + dx, 0.21, 1.25 + dz), (0.05, 0.42, 0.05), wood_dark)
    # 床（角落）
    mb.box((2.55, 0.28, 0.85), (1.4, 0.36, 2.2), _c("#cdd9f2"))
    mb.box((2.55, 0.55, 0.85), (1.32, 0.22, 2.1), _c("#e8eefb"))
    mb.box((2.55, 0.68, -0.05), (1.0, 0.16, 0.5), _c("#f7f7ff"))
    mb.box((2.55, 0.62, 1.2), (1.3, 0.12, 0.9), _c("#b9cdf0"))
    # 绿植
    for x, z in ((-3.0, 1.9), (2.9, 2.4), (-0.4, -2.25)):
        mb.box((x, 0.2, z), (0.34, 0.4, 0.34), _c("#d9a77e"))
        mb.cylinder((x, 0.4, z), 0.3, 0.65, _c("#8fce8f"), 6)
        mb.cylinder((x, 0.9, z), 0.2, 0.2, _c("#a5dba5"), 6)
    # 落地灯
    mb.cylinder((-1.1, 0.02, 2.5), 0.18, 0.05, _c("#e6d3bd"), 8)
    mb.cylinder((-1.1, 0.07, 2.5), 0.03, 1.5, _c("#c9b28f"), 6)
    mb.cylinder((-1.1, 1.55, 2.5), 0.22, 0.3, _c("#ffd479"), 8)
    # 露台
    mb.plane((0, 0.1, 2.95), (3.2, 1.5), _c("#e8dcc8"))
    mb.box((0, 0.62, 3.66), (3.2, 1.0, 0.08), _c("#f0e2d2"))
    for dx in (-1.55, 1.55):
        mb.box((dx, 0.62, 3.6), (0.08, 1.0, 0.12), cream)


def build_classroom(mb: MeshBuilder) -> None:
    cream = _c("#fbf5ec")
    wood = _c("#e6c9a8")
    wood_dark = _c("#d3b28c")
    mb.plane((0, 0, 0), (9.0, 6.6), _c("#efe9df"))
    mb.box((0, 1.6, -3.36), (9.0, 3.2, 0.14), cream)
    mb.box((-4.56, 1.6, 0), (0.14, 3.2, 6.6), cream)
    mb.box((0, 3.26, -3.3), (9.2, 0.14, 0.2), _c("#e6dccd"))
    # 黑板 + 讲台
    mb.box((-1.8, 1.65, -3.26), (3.4, 1.5, 0.08), _c("#3f6b57"))
    mb.box((-1.8, 2.45, -3.22), (3.6, 0.1, 0.12), _c("#c8a273"))
    mb.box((-1.8, 0.84, -3.22), (3.6, 0.1, 0.12), _c("#c8a273"))
    # 课桌与椅
    for row in range(3):
        for col in range(3):
            x = -2.8 + col * 2.0
            z = -1.5 + row * 1.75
            mb.box((x, 0.7, z), (1.15, 0.07, 0.55), wood)
            _legs(mb, x, z, 1.15, 0.55, 0.66, wood_dark, 0.06)
            mb.box((x, 0.42, z + 0.62), (0.45, 0.06, 0.45), wood)
            mb.box((x, 0.7, z + 0.84), (0.45, 0.55, 0.06), wood_dark)
            for dx in (-0.18, 0.18):
                for dz in (-0.18, 0.18):
                    mb.box((x + dx, 0.2, z + 0.62 + dz), (0.05, 0.4, 0.05), wood_dark)
    # 书架 / 讲桌 / 窗
    for k in range(3):
        mb.box((4.0, 0.5 + k * 0.7, -2.9), (0.7, 0.08, 1.6), _c("#c8a273"))
        for i in range(5):
            mb.box((4.0, 0.62 + k * 0.7, -3.5 + i * 0.3), (0.5, 0.26, 0.16), _c(["#c96f6f", "#6f9ec9", "#c9b06f"][i % 3]))
    mb.box((4.0, 1.6, -3.3), (0.8, 2.2, 0.12), _c("#c8a273"))
    mb.box((-3.9, 1.55, -2.1), (1.3, 1.5, 0.06), _c("#bfe4f2"))
    mb.box((-3.9, 0.8, -2.06), (1.4, 0.08, 0.1), cream)
    # 操场
    mb.plane((0, -0.005, 4.7), (7.4, 3.6), _c("#a8d99a"))
    mb.plane((0, 0.005, 4.7), (6.4, 2.5), _c("#e88a6a"))
    mb.plane((0, 0.012, 4.7), (5.1, 1.5), _c("#8fd18a"))
    for x, z in ((-3.2, 3.6), (3.0, 3.7), (-3.0, 5.6), (3.2, 5.5)):
        mb.box((x, 0.15, z), (0.3, 0.3, 0.3), _c("#a9815f"))
        mb.cylinder((x, 0.3, z), 0.35, 0.9, _c("#7fc47f"), 6)


def build_mall(mb: MeshBuilder) -> None:
    cream = _c("#fdf8f2")
    wood = _c("#e3c8a2")
    mb.plane((0, 0, 0), (10.0, 7.0), _c("#f2ece4"))
    mb.box((0, 2.0, -3.56), (10.0, 4.0, 0.14), cream)
    mb.box((-5.06, 2.0, 0), (0.14, 4.0, 7.0), cream)
    mb.box((0, 4.06, -3.5), (10.2, 0.14, 0.2), _c("#e8e0d4"))
    # 二层楼板 + 栏杆
    mb.box((0, 3.0, 1.3), (10.0, 0.18, 4.6), _c("#e8e0d4"))
    mb.box((0, 3.55, 3.55), (10.0, 0.1, 0.08), _c("#c9c2b8"))
    for x in range(-4, 5):
        mb.box((x, 3.3, 3.55), (0.05, 0.5, 0.05), _c("#c9c2b8"))
    # 扶梯
    for k in range(9):
        mb.box((0.4, 0.3 + k * 0.31, 0.9 + k * 0.33), (1.5, 0.12, 0.48), _c("#cfd3da"))
        mb.box((0.4, 0.55 + k * 0.31, 0.9 + k * 0.33), (1.5, 0.06, 0.06), _c("#b8bdc7"))
    # 货架
    for x in (-3.9, -2.3):
        mb.box((x, 1.05, -2.3), (1.0, 2.1, 2.2), wood)
        for k in range(4):
            mb.box((x, 0.35 + k * 0.5, -2.3), (0.9, 0.06, 2.05), _c("#d3b28c"))
            for i in range(6):
                mb.box((x - 0.3 + (i % 3) * 0.3, 0.5 + k * 0.5, -2.9 + (i // 3) * 0.9),
                       (0.22, 0.24, 0.2), _c(["#c96f6f", "#6f9ec9", "#c9b06f", "#9ec96f"][i % 4]))
    # 柜台
    mb.box((3.3, 0.55, -2.4), (2.4, 1.1, 1.2), _c("#e8cba8"))
    mb.box((3.3, 1.15, -2.4), (2.5, 0.12, 1.3), _c("#d9b98a"))
    for dx in (-0.6, 0.6):
        mb.box((3.3 + dx, 0.55, -1.79), (1.1, 0.9, 0.03), _c("#dcc0a2"))
    # 指示牌 / 桌椅 / 植物
    mb.box((2.4, 0.95, 2.3), (0.55, 1.9, 0.1), _c("#ffb7c5"))
    mb.box((2.4, 0.3, 2.3), (0.65, 0.6, 0.4), _c("#f0c8d2"))
    mb.box((-1.4, 0.5, 2.5), (1.2, 0.08, 0.8), _c("#e6c9a8"))
    _legs(mb, -1.4, 2.5, 1.2, 0.8, 0.46, _c("#d3b28c"))
    for x, z in ((-4.5, 2.7), (4.5, 2.5), (4.5, -2.9)):
        mb.box((x, 0.2, z), (0.4, 0.4, 0.4), _c("#d9a77e"))
        mb.cylinder((x, 0.4, z), 0.34, 0.8, _c("#8fce8f"), 6)


def build_all(out_dir: str | Path) -> dict:
    out = Path(out_dir)
    scenes = {"home": build_home, "classroom": build_classroom, "mall": build_mall}
    result = {}
    for name, fn in scenes.items():
        mb = MeshBuilder()
        fn(mb)
        path = out / f"{name}.glb"
        mb.build(path)
        result[name] = {"path": str(path), "bytes": path.stat().st_size,
                        "vertices": len(mb.positions) // 3, "triangles": len(mb.indices) // 3}
    return result


if __name__ == "__main__":
    import sys
    target = sys.argv[1] if len(sys.argv) > 1 else str(Path(__file__).resolve().parent.parent.parent / "static" / "models")
    print(json.dumps(build_all(target), ensure_ascii=False, indent=2))
