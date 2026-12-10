"""H3-only legacy T-layout preset; never a core RGB/HDF5 camera contract.

Panel names here are declared layout slots, not inferred camera roles. Existing
H3 callers select this preset by using this adapter; arbitrary core views need
not be composed into it. The historical H3 raster algorithms remain unchanged.
"""
from __future__ import annotations

from dataclasses import dataclass

LEGACY_LAYOUT_PRESET = "h3-legacy-t-layout-v1"

# 1280x1080 T layout 的相机面板：view -> (y0, y1, x0, x1)
T_LAYOUT_PANELS = {"head": (0, 720, 0, 1280), "left_wrist": (720, 1080, 0, 640), "right_wrist": (720, 1080, 640, 1280)}


@dataclass(frozen=True)
class H3SpatialContract:
    """H3 视频的单一、对证据可见的坐标系。

    模拟器的活动三视图栅格是 1280x1080（32:27）。MiniMax H3 在 1024x768 的 4:3 画布上渲染。因此
    这条路线先在两侧各补齐 80 像素，再做统一的 1440x1080 -> 1024x768 缩放。活动图像
    在 H3 画布上占据 x=[57, 967)。拼装时裁剪该活动区并缩放回 1280x1080；H3 永远不会
    看到被拉伸的活动栅格。
    """

    contract_id: str = "h3-guttered-active-1280x1080-v1"
    active_width: int = 1280
    active_height: int = 1080
    padded_width: int = 1440
    padded_height: int = 1080
    input_gutter: int = 80
    canvas_width: int = 1024
    canvas_height: int = 768
    canvas_active_x0: int = 57
    canvas_active_x1: int = 967

    @property
    def canvas_active_width(self) -> int:
        return self.canvas_active_x1 - self.canvas_active_x0

    @property
    def canvas_head_height(self) -> int:
        return int(round(self.canvas_height * 720 / 1080))

    def canvas_views(self) -> dict[str, tuple[int, int, int, int]]:
        """H3 画布上的相机面板：view -> (y0, y1, x0, x1)。"""
        x0, x1, hy = self.canvas_active_x0, self.canvas_active_x1, self.canvas_head_height
        xm = (x0 + x1) // 2
        return {"head": (0, hy, x0, x1), "left_wrist": (hy, self.canvas_height, x0, xm),
                "right_wrist": (hy, self.canvas_height, xm, x1)}

    def to_dict(self) -> dict[str, int | str | list[int]]:
        return {
            "contract_id": self.contract_id,
            "layout_preset": LEGACY_LAYOUT_PRESET,
            "scope": "h3-adapter-only",
            "source_active_size": [self.active_width, self.active_height],
            "padded_size": [self.padded_width, self.padded_height],
            "input_gutter_px": self.input_gutter,
            "h3_canvas_size": [self.canvas_width, self.canvas_height],
            "canvas_active_x": [self.canvas_active_x0, self.canvas_active_x1],
            "final_output_size": [self.active_width, self.active_height],
            "final_transform": "crop-active-then-lanczos-resize",
        }

    def ffmpeg_to_canvas(self) -> str:
        return (
            f"scale={self.active_width}:{self.active_height}:flags=lanczos,"
            f"pad={self.padded_width}:{self.padded_height}:{self.input_gutter}:0:color=black,"
            f"scale={self.canvas_width}:{self.canvas_height}:flags=lanczos,"
            f"drawbox=x=0:y=0:w={self.canvas_active_x0}:h={self.canvas_height}:"
            "color=black:t=fill,"
            f"drawbox=x={self.canvas_active_x1}:y=0:"
            f"w={self.canvas_width - self.canvas_active_x1}:h={self.canvas_height}:"
            "color=black:t=fill,setsar=1"
        )

    def ffmpeg_canvas_to_active(self) -> str:
        return (
            f"crop={self.canvas_active_width}:{self.canvas_height}:{self.canvas_active_x0}:0,"
            f"scale={self.active_width}:{self.active_height}:flags=lanczos,setsar=1"
        )


SPATIAL = H3SpatialContract()
