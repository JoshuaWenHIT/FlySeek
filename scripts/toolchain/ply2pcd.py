#!/usr/bin/env python3
"""Convert a (binary/ascii) PLY point cloud to a PCL-compatible binary PCD (x y z float32).

Mainly used to turn a Hierarchical-3DGS COLMAP sparse cloud
(<scene>/camera_calibration/aligned/sparse/0/points3D.ply) into the
scene_data/pcd_map/<env>.pcd that tool_ws/traj_gen expects.

Outliers far from the scene core blow up the voxel map, so an axis-aligned
crop is applied before writing.

Example:
    python scripts/toolchain/ply2pcd.py \
        --ply envs/gs/env_gs_urban_dense/camera_calibration/aligned/sparse/0/points3D.ply \
        --out scene_data/pcd_map/env_gs_urban_dense.pcd \
        --xmin -55 --xmax 55 --ymin -55 --ymax 55 --zmin -35 --zmax 15
"""
import argparse
import struct

import numpy as np

_TYPE_MAP = {
    "float": "f", "float32": "f", "double": "d", "float64": "d",
    "uchar": "B", "uint8": "B", "char": "b", "int8": "b",
    "ushort": "H", "uint16": "H", "short": "h", "int16": "h",
    "uint": "I", "uint32": "I", "int": "i", "int32": "i",
}


def read_ply_xyz(path):
    with open(path, "rb") as f:
        fmt = None
        nverts = 0
        props = []
        in_vertex = False
        while True:
            line = f.readline().decode("ascii", "ignore").strip()
            if line.startswith("format"):
                fmt = line.split()[1]
            elif line.startswith("element vertex"):
                nverts = int(line.split()[2])
                in_vertex = True
            elif line.startswith("element"):
                in_vertex = False
            elif line.startswith("property") and in_vertex:
                props.append(line.split())
            elif line == "end_header":
                break
        names = [p[-1] for p in props]
        types = [p[1] for p in props]
        xi, yi, zi = names.index("x"), names.index("y"), names.index("z")
        if fmt and fmt.startswith("binary"):
            order = "<" if "little" in fmt else ">"
            sfmt = order + "".join(_TYPE_MAP[t] for t in types)
            sz = struct.calcsize(sfmt)
            data = f.read(sz * nverts)
            arr = np.frombuffer(data, dtype=np.dtype([(n, _TYPE_MAP[t]) for n, t in zip(names, types)]))
            pts = np.stack([arr["x"], arr["y"], arr["z"]], axis=1).astype(np.float32)
        else:
            pts = np.empty((nverts, 3), dtype=np.float32)
            for i in range(nverts):
                row = f.readline().split()
                pts[i] = (float(row[xi]), float(row[yi]), float(row[zi]))
    return pts


def write_pcd_binary(path, pts):
    n = len(pts)
    header = (
        "# .PCD v0.7 - Point Cloud Data file format\n"
        "VERSION 0.7\n"
        "FIELDS x y z\n"
        "SIZE 4 4 4\n"
        "TYPE F F F\n"
        "COUNT 1 1 1\n"
        f"WIDTH {n}\n"
        "HEIGHT 1\n"
        "VIEWPOINT 0 0 0 1 0 0 0\n"
        f"POINTS {n}\n"
        "DATA binary\n"
    )
    with open(path, "wb") as f:
        f.write(header.encode("ascii"))
        f.write(np.ascontiguousarray(pts, dtype="<f4").tobytes())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ply", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--xmin", type=float, default=-1e9)
    ap.add_argument("--xmax", type=float, default=1e9)
    ap.add_argument("--ymin", type=float, default=-1e9)
    ap.add_argument("--ymax", type=float, default=1e9)
    ap.add_argument("--zmin", type=float, default=-1e9)
    ap.add_argument("--zmax", type=float, default=1e9)
    args = ap.parse_args()

    pts = read_ply_xyz(args.ply)
    n0 = len(pts)
    m = (
        (pts[:, 0] >= args.xmin) & (pts[:, 0] <= args.xmax)
        & (pts[:, 1] >= args.ymin) & (pts[:, 1] <= args.ymax)
        & (pts[:, 2] >= args.zmin) & (pts[:, 2] <= args.zmax)
    )
    pts = pts[m]
    write_pcd_binary(args.out, pts)
    print(f"read {n0} pts -> kept {len(pts)} after crop -> {args.out}")


if __name__ == "__main__":
    main()
