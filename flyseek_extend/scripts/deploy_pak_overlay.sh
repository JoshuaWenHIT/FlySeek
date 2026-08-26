#!/usr/bin/env bash
# ============================================================================
# FlySeek pak overlay 部署器
#
# 把 UE 端打包出来的 .pak overlay 安全地落到 AirVLN 二进制的 ~mods/ 目录，
# 并把 manifest 拷到 flyseek_extend/output/assets/ 备查。
#
# 使用：
#   bash deploy_pak_overlay.sh \
#        --pak  /home/sata/JoshuaWen/Scenes/UE4/flyseek_humans_001_P.pak \
#        --manifest /home/sata/JoshuaWen/Scenes/UE4/pak_manifest_v1.json \
#        --env env_airsim_16
#
# 不带参数时用上面这组默认值（针对当前机器）。
# ============================================================================

set -euo pipefail

# ---- defaults --------------------------------------------------------------
DEFAULT_PAK="/home/sata/JoshuaWen/Scenes/UE4/flyseek_humans_001_P.pak"
DEFAULT_MANIFEST="/home/sata/JoshuaWen/Scenes/UE4/pak_manifest_v1.json"
DEFAULT_ENV="env_airsim_16"

PAK_SRC="$DEFAULT_PAK"
MANIFEST_SRC="$DEFAULT_MANIFEST"
ENV_NAME="$DEFAULT_ENV"
DRY_RUN=0

# ---- arg parsing -----------------------------------------------------------
while [[ $# -gt 0 ]]; do
    case "$1" in
        --pak)       PAK_SRC="$2"; shift 2 ;;
        --manifest)  MANIFEST_SRC="$2"; shift 2 ;;
        --env)       ENV_NAME="$2"; shift 2 ;;
        --dry-run)   DRY_RUN=1; shift ;;
        -h|--help)
            sed -n '2,15p' "$0"
            exit 0
            ;;
        *)
            echo "unknown arg: $1" >&2
            exit 2
            ;;
    esac
done

# ---- locate repo root (script lives in flyseek_extend/scripts/) -----------
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"

TARGET_PAKS_DIR="$REPO_ROOT/envs/airsim/$ENV_NAME/LinuxNoEditor/AirVLN/Content/Paks"
TARGET_MODS_DIR="$TARGET_PAKS_DIR/~mods"
MANIFEST_DEST_DIR="$REPO_ROOT/flyseek_extend/output/assets"
PAK_BASENAME="$(basename "$PAK_SRC")"
MANIFEST_BASENAME="$(basename "$MANIFEST_SRC")"

echo "========================================================================"
echo "FlySeek pak overlay deployment"
echo "========================================================================"
echo "Source pak       : $PAK_SRC"
echo "Source manifest  : $MANIFEST_SRC"
echo "Target env       : $ENV_NAME"
echo "Target ~mods dir : $TARGET_MODS_DIR"
echo "Manifest archive : $MANIFEST_DEST_DIR"
[[ $DRY_RUN -eq 1 ]] && echo "MODE             : DRY-RUN (no files copied)"
echo "------------------------------------------------------------------------"

# ---- pre-flight ------------------------------------------------------------
fatal() { echo "[ERROR] $*" >&2; exit 3; }

[[ -f "$PAK_SRC" ]] || fatal "pak file not found: $PAK_SRC"
[[ -f "$MANIFEST_SRC" ]] || fatal "manifest not found: $MANIFEST_SRC"
[[ -d "$TARGET_PAKS_DIR" ]] || fatal "AirVLN Paks dir not found: $TARGET_PAKS_DIR
  (是否环境名 $ENV_NAME 对？或仿真器二进制未安装？)"

# Pak naming sanity check: UE pak overlay 的命名约定要求 *_P.pak 才会被识别为 patch
if [[ ! "$PAK_BASENAME" =~ _P\.pak$ ]]; then
    echo "[WARN] pak 文件名不以 '_P.pak' 结尾：$PAK_BASENAME"
    echo "       UE 的 PakLoader 只识别 '*_P.pak' 形式的 patch pak，可能不会加载。"
fi

# ---- show diff with existing ~mods/ ---------------------------------------
if [[ -d "$TARGET_MODS_DIR" ]]; then
    echo "[info] 已存在 ~mods/ 目录："
    ls -la "$TARGET_MODS_DIR" | sed 's/^/        /'
    if [[ -f "$TARGET_MODS_DIR/$PAK_BASENAME" ]]; then
        SRC_HASH=$(md5sum "$PAK_SRC" | cut -d' ' -f1)
        DST_HASH=$(md5sum "$TARGET_MODS_DIR/$PAK_BASENAME" | cut -d' ' -f1)
        if [[ "$SRC_HASH" == "$DST_HASH" ]]; then
            echo "[info] 目标位置已存在同名 pak 且 MD5 一致，无需重复部署。"
        else
            echo "[warn] 目标位置已存在同名 pak 但 MD5 不同（$DST_HASH ↔ $SRC_HASH）"
            echo "       将备份旧 pak 为 ${PAK_BASENAME}.bak.$(date +%Y%m%d_%H%M%S)"
        fi
    fi
else
    echo "[info] ~mods/ 目录不存在，将创建。"
fi
echo "------------------------------------------------------------------------"

[[ $DRY_RUN -eq 1 ]] && { echo "DRY-RUN 结束，未做任何修改。"; exit 0; }

# ---- do the deployment -----------------------------------------------------
mkdir -p "$TARGET_MODS_DIR"
mkdir -p "$MANIFEST_DEST_DIR"

# Backup existing pak if it would be overwritten with different content
if [[ -f "$TARGET_MODS_DIR/$PAK_BASENAME" ]]; then
    SRC_HASH=$(md5sum "$PAK_SRC" | cut -d' ' -f1)
    DST_HASH=$(md5sum "$TARGET_MODS_DIR/$PAK_BASENAME" | cut -d' ' -f1)
    if [[ "$SRC_HASH" != "$DST_HASH" ]]; then
        BACKUP="${PAK_BASENAME}.bak.$(date +%Y%m%d_%H%M%S)"
        mv "$TARGET_MODS_DIR/$PAK_BASENAME" "$TARGET_MODS_DIR/$BACKUP"
        echo "[ok] backed up old pak → $TARGET_MODS_DIR/$BACKUP"
    fi
fi

cp -v "$PAK_SRC" "$TARGET_MODS_DIR/"
cp -v "$MANIFEST_SRC" "$MANIFEST_DEST_DIR/"

# also drop a sibling manifest in ~mods so on-disk content is self-describing
cp -v "$MANIFEST_SRC" "$TARGET_MODS_DIR/"

echo "------------------------------------------------------------------------"
echo "[ok] Deployment complete."
echo
echo "Next steps:"
echo "  1. (Terminal A) start AirVLN:"
echo "       cd $REPO_ROOT"
echo "       bash envs/airsim/$ENV_NAME/LinuxNoEditor/start.sh"
echo
echo "  2. (Terminal B) probe to confirm pak loaded:"
echo "       cd $REPO_ROOT/flyseek_extend"
echo "       python scripts/probe_airsim_assets.py --filter FlySeek"
echo
echo "     期望看到至少 1 个 'BP_FlySeek*' 资产（来自 Sophie）"
echo
echo "  3. (Terminal B) end-to-end smoke test:"
echo "       python scripts/smoke_test_spawn_and_capture.py"
echo "========================================================================"
