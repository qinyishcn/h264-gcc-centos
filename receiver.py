#!/usr/bin/env python3
"""
H.264 + GCC Video Receiver

GStreamer receiver: UDP → RTP depayload → H.264 decode → display/file.
Uses element-by-element pipeline construction.
"""

import sys
import time
import signal
import argparse
import threading
import gi

gi.require_version('Gst', '1.0')
from gi.repository import Gst, GLib

Gst.init(None)


class GCCReceiver:
    def __init__(self, args):
        self.args = args
        self.pipeline = None
        self.loop = None
        self.running = False

    def build_pipeline(self):
        """Build pipeline element by element."""
        self.pipeline = Gst.Pipeline.new('h264-gcc-receiver')

        # UDP source
        src = Gst.ElementFactory.make('udpsrc', 'rtp_src')
        src.set_property('port', self.args.rtp_port)
        caps = Gst.caps_from_string('application/x-rtp,media=video,encoding-name=H264,clock-rate=90000')
        src.set_property('caps', caps)

        # RTP depayloader
        depayloader = Gst.ElementFactory.make('rtph264depay', 'rtp_depayloader')

        # H.264 parser
        parser = Gst.ElementFactory.make('h264parse', 'h264_parser')
        parser.set_property('config-interval', -1)

        # Decoder
        decoder = Gst.ElementFactory.make('avdec_h264', 'h264_decoder')

        # Video convert
        vconvert = Gst.ElementFactory.make('videoconvert', 'convert')

        # Sink
        if self.args.output == 'display':
            sink = Gst.ElementFactory.make('autovideosink', 'video_sink')
            sink.set_property('sync', True)
        elif self.args.output == 'file':
            sink = Gst.ElementFactory.make('filesink', 'video_sink')
            sink.set_property('location', self.args.output_file)
            sink.set_property('sync', False)
        else:
            sink = Gst.ElementFactory.make('fakesink', 'video_sink')
            sink.set_property('sync', False)
            sink.set_property('silent', True)

        # Add all elements
        for elem in [src, depayloader, parser, decoder, vconvert, sink]:
            self.pipeline.add(elem)

        # Link: src → depayloader → parser → decoder → convert → sink
        if not src.link(depayloader):
            print("ERROR: Failed to link src → depayloader")
            return False
        if not depayloader.link(parser):
            print("ERROR: Failed to link depayloader → parser")
            return False
        if not parser.link(decoder):
            print("ERROR: Failed to link parser → decoder")
            return False
        if not decoder.link(vconvert):
            print("ERROR: Failed to link decoder → convert")
            return False
        if not vconvert.link(sink):
            print("ERROR: Failed to link convert → sink")
            return False

        return True

    def start(self):
        if not self.build_pipeline():
            sys.exit(1)

        bus = self.pipeline.get_bus()
        bus.add_signal_watch()
        bus.connect('message::error', self._on_error)
        bus.connect('message::eos', self._on_eos)
        bus.connect('message::warning', self._on_warning)

        ret = self.pipeline.set_state(Gst.State.PLAYING)
        if ret == Gst.StateChangeReturn.FAILURE:
            print("ERROR: Failed to set pipeline to PLAYING")
            sys.exit(1)

        print(f"✅ Receiver started on port {self.args.rtp_port}")

        self.running = True
        self.loop = GLib.MainLoop()
        self.stats_thread = threading.Thread(target=self._stats_loop, daemon=True)
        self.stats_thread.start()

        try:
            self.loop.run()
        except KeyboardInterrupt:
            pass
        finally:
            self.stop()

    def stop(self):
        self.running = False
        if self.pipeline:
            self.pipeline.set_state(Gst.State.NULL)
        if self.loop and self.loop.is_running():
            self.loop.quit()
        print("\n🛑 Receiver stopped")

    def _stats_loop(self):
        time.sleep(2)
        while self.running:
            time.sleep(3)
            try:
                sink = self.pipeline.get_by_name('video_sink')
                if sink:
                    stats = sink.get_property('stats')
                    if stats:
                        fps = stats.get_value('fps')
                        rendered = stats.get_value('rendered')
                        print(f"📊 RX FPS: {fps} | Rendered: {rendered}")
            except Exception:
                pass

    def _on_error(self, bus, msg):
        err, debug = msg.parse_error()
        print(f"❌ Error: {err.message}")
        self.stop()

    def _on_eos(self, bus, msg):
        print("📹 End of stream")
        self.stop()

    def _on_warning(self, bus, msg):
        warn, debug = msg.parse_warning()
        print(f"⚠️  Warning: {warn.message}")


def parse_args():
    parser = argparse.ArgumentParser(description='H.264 + GCC Video Receiver')
    parser.add_argument('--output', choices=['display', 'file', 'fakesink'], default='fakesink')
    parser.add_argument('--output-file', type=str, default='output.h264')
    parser.add_argument('--rtp-port', type=int, default=5004)
    parser.add_argument('--stats-interval', type=float, default=1.0)
    return parser.parse_args()


if __name__ == '__main__':
    args = parse_args()
    receiver = GCCReceiver(args)
    signal.signal(signal.SIGINT, lambda s, f: receiver.stop())
    signal.signal(signal.SIGTERM, lambda s, f: receiver.stop())
    receiver.start()
