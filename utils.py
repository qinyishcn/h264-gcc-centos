#!/usr/bin/env python3
"""
GStreamer utility helpers for H.264 + GCC video transmission.
"""

import gi
gi.require_version('Gst', '1.0')
from gi.repository import Gst


def gst_element_stats(pipeline, element_name):
    """
    Get statistics from a GStreamer element.

    Args:
        pipeline: Gst.Pipeline
        element_name: Name of the element to query

    Returns:
        dict of statistics or None
    """
    element = pipeline.get_by_name(element_name)
    if not element:
        return None

    stats = element.get_property('stats')
    if not stats:
        return None

    result = {}
    # Parse various stat fields
    for key in ['bitrate', 'dropped-framerate', 'frames-encoded',
                'frames-rendered', 'latency', 'encoding-bitrate']:
        try:
            val = stats.get_value(key)
            if val is not None:
                result[key] = val
        except:
            pass

    return result


def print_pipeline_state(pipeline):
    """Print the state of all elements in a pipeline."""
    for element in pipeline.iterate_elements():
        state = element.get_state(0)
        print(f"  {element.get_name()}: {state.value_name}")


def wait_for_eos(pipeline, timeout=None):
    """
    Wait for EOS message on pipeline bus.

    Args:
        pipeline: Gst.Pipeline
        timeout: Optional timeout in seconds

    Returns:
        True if EOS received, False on timeout
    """
    import threading

    bus = pipeline.get_bus()
    result = {'eos': False}

    def bus_handler(bus, message):
        if message.type == Gst.MessageType.EOS:
            result['eos'] = True
        return True

    bus.add_watch(bus_handler)

    if timeout:
        start = time.time()
        while not result['eos'] and time.time() - start < timeout:
            pass
    else:
        while not result['eos']:
            pass

    return result['eos']


def create_caps_string(width=1280, height=720, fps=30, format='I420'):
    """
    Create a GStreamer caps string for raw video.

    Args:
        width: Video width
        height: Video height
        fps: Framerate
        format: Pixel format

    Returns:
        Caps string
    """
    return f'video/x-raw,width={width},height={height},framerate={fps}/1,format={format}'


def get_x264_presets():
    """Return available x264 presets with descriptions."""
    return {
        'ultrafast': 'Fastest encoding, lowest quality',
        'superfast': 'Very fast encoding',
        'veryfast': 'Fast encoding',
        'faster': 'Faster encoding',
        'fast': 'Fast encoding',
        'medium': 'Balanced (default x264)',
        'slow': 'Better compression',
        'slower': 'Even better compression',
        'veryslow': 'Best compression, slowest',
    }


def get_h264_profiles():
    """Return available H.264 profiles."""
    return {
        'baseline': 'Lowest complexity, no B-frames',
        'main': 'Medium complexity, supports B-frames',
        'high': 'Highest compression efficiency',
    }


def format_bitrate(kbps):
    """Format bitrate for display."""
    if kbps >= 1000:
        return f"{kbps / 1000:.1f} Mbps"
    return f"{kbps} kbps"


def format_bytes(bytes_val):
    """Format byte count for display."""
    if bytes_val >= 1024 * 1024:
        return f"{bytes_val / (1024 * 1024):.1f} MB"
    elif bytes_val >= 1024:
        return f"{bytes_val / 1024:.1f} KB"
    return f"{bytes_val} B"
