#!/usr/bin/env python3
"""
H.264 + GCC Video System - Integration Test

Runs sender and receiver in a single process using GLib threads.
"""

import sys
import time
import gi

gi.require_version('Gst', '1.0')
from gi.repository import Gst, GLib

Gst.init(None)


def main():
    print("🧪 H.264 Video Integration Test")
    print("=" * 50)

    # ========== RECEIVER ==========
    print("\n📦 Building receiver pipeline...")
    rx_pipeline = Gst.Pipeline.new('rx-test')

    rx_src = Gst.ElementFactory.make('udpsrc', 'rx_src')
    rx_src.set_property('port', 5004)
    rx_src.set_property('caps',
        Gst.caps_from_string('application/x-rtp,media=video,encoding-name=H264,clock-rate=90000'))

    rx_depay = Gst.ElementFactory.make('rtph264depay', 'rx_depay')
    rx_parser = Gst.ElementFactory.make('h264parse', 'rx_parser')
    rx_parser.set_property('config-interval', -1)
    rx_decoder = Gst.ElementFactory.make('avdec_h264', 'rx_decoder')
    rx_convert = Gst.ElementFactory.make('videoconvert', 'rx_convert')
    rx_sink = Gst.ElementFactory.make('fakesink', 'rx_sink')
    rx_sink.set_property('sync', False)
    rx_sink.set_property('silent', True)

    for e in [rx_src, rx_depay, rx_parser, rx_decoder, rx_convert, rx_sink]:
        rx_pipeline.add(e)

    rx_src.link(rx_depay)
    rx_depay.link(rx_parser)
    rx_parser.link(rx_decoder)
    rx_decoder.link(rx_convert)
    rx_convert.link(rx_sink)

    # ========== SENDER ==========
    print("📦 Building sender pipeline...")
    tx_pipeline = Gst.Pipeline.new('tx-test')

    tx_src = Gst.ElementFactory.make('videotestsrc', 'tx_src')
    tx_src.set_property('is-live', True)
    tx_src.set_property('pattern', 'ball')

    tx_convert = Gst.ElementFactory.make('videoconvert', 'tx_convert')
    tx_enc = Gst.ElementFactory.make('x264enc', 'tx_encoder')
    tx_enc.set_property('tune', 'zerolatency')
    tx_enc.set_property('speed-preset', 'ultrafast')
    tx_enc.set_property('bitrate', 2000)
    tx_enc.set_property('key-int-max', 60)
    tx_enc.set_property('bframes', 0)
    tx_enc.set_property('threads', 2)
    tx_enc.set_property('byte-stream', True)
    tx_enc.set_property('aud', True)
    tx_enc.set_property('rc-lookahead', 0)

    tx_parser = Gst.ElementFactory.make('h264parse', 'tx_parser')
    tx_parser.set_property('config-interval', -1)

    tx_pay = Gst.ElementFactory.make('rtph264pay', 'tx_payloader')
    tx_pay.set_property('pt', 96)
    tx_pay.set_property('mtu', 1400)
    tx_pay.set_property('config-interval', -1)

    tx_sink = Gst.ElementFactory.make('udpsink', 'tx_sink')
    tx_sink.set_property('host', '127.0.0.1')
    tx_sink.set_property('port', 5004)
    tx_sink.set_property('sync', False)
    tx_sink.set_property('async', False)

    for e in [tx_src, tx_convert, tx_enc, tx_parser, tx_pay, tx_sink]:
        tx_pipeline.add(e)

    tx_src.link(tx_convert)
    tx_convert.link(tx_enc)
    tx_enc.link(tx_parser)
    tx_parser.link(tx_pay)
    tx_pay.link(tx_sink)

    # ========== START ==========
    print("\n🚀 Starting receiver...")
    ret = rx_pipeline.set_state(Gst.State.PLAYING)
    print(f"   Receiver state: {ret}")

    time.sleep(0.5)

    print("🚀 Starting sender...")
    ret = tx_pipeline.set_state(Gst.State.PLAYING)
    print(f"   Sender state: {ret}")

    # ========== MONITOR ==========
    print("\n📊 Monitoring for 10 seconds...")
    start = time.time()

    rx_bus = rx_pipeline.get_bus()
    tx_bus = tx_pipeline.get_bus()

    while time.time() - start < 10:
        time.sleep(1)
        elapsed = time.time() - start

        # Check for errors
        for name, bus in [("RX", rx_bus), ("TX", tx_bus)]:
            msg = bus.pop_filtered(Gst.MessageType.ERROR)
            if msg:
                err, debug = msg.parse_error()
                print(f"   ❌ {name} ERROR: {err.message}")

        # Get RX stats
        try:
            stats = rx_sink.get_property('stats')
            if stats:
                fps = stats.get_value('fps')
                rendered = stats.get_value('rendered')
                print(f"   [{elapsed:.0f}s] RX FPS: {fps} | Rendered: {rendered}")
        except Exception as ex:
            print(f"   [{elapsed:.0f}s] RX stats: {ex}")

    # ========== STOP ==========
    print("\n🛑 Stopping...")
    tx_pipeline.set_state(Gst.State.NULL)
    rx_pipeline.set_state(Gst.State.NULL)

    print("\n" + "=" * 50)
    print("✅ Integration test complete!")
    print("=" * 50)


if __name__ == '__main__':
    main()
