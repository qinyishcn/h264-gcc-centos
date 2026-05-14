#!/usr/bin/env python3
"""
H.264 + GCC Video Sender

GStreamer sender with x264 encoding → RTP payload → UDP.
Uses element-by-element pipeline construction (no parse_launch quoting issues).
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


class GCCSender:
    def __init__(self, args):
        self.args = args
        self.pipeline = None
        self.loop = None
        self.running = False

    def build_pipeline(self):
        """Build pipeline element by element."""
        self.pipeline = Gst.Pipeline.new('h264-gcc-sender')

        # Source
        if self.args.source == 'test':
            src = Gst.ElementFactory.make('videotestsrc', 'video_src')
            src.set_property('is-live', True)
            src.set_property('pattern', self.args.test_pattern)
        else:
            src = Gst.ElementFactory.make('filesrc', 'video_src')
            src.set_property('location', self.args.source)

        # Video convert
        vconvert = Gst.ElementFactory.make('videoconvert', 'convert')

        # x264 encoder
        encoder = Gst.ElementFactory.make('x264enc', 'encoder')
        encoder.set_property('tune', 'zerolatency')
        encoder.set_property('speed-preset', self.args.encoder_preset)
        encoder.set_property('bitrate', self.args.bitrate)
        encoder.set_property('key-int-max', self.args.keyframe_interval)
        encoder.set_property('bframes', 0)
        encoder.set_property('threads', self.args.encoder_threads)
        encoder.set_property('byte-stream', True)
        encoder.set_property('aud', True)
        encoder.set_property('rc-lookahead', 0)

        # H.264 parser
        parser = Gst.ElementFactory.make('h264parse', 'h264_parser')
        parser.set_property('config-interval', -1)

        # RTP payloader
        payloader = Gst.ElementFactory.make('rtph264pay', 'rtp_payloader')
        payloader.set_property('pt', 96)
        payloader.set_property('mtu', self.args.mtu)
        payloader.set_property('config-interval', -1)

        # UDP sink
        sink = Gst.ElementFactory.make('udpsink', 'rtp_sink')
        sink.set_property('host', self.args.host)
        sink.set_property('port', self.args.rtp_port)
        sink.set_property('sync', False)
        sink.set_property('async', False)

        # Add all elements
        for elem in [src, vconvert, encoder, parser, payloader, sink]:
            self.pipeline.add(elem)

        # Link: src → convert → encoder → parser → payloader → sink
        if not src.link(vconvert):
            print("ERROR: Failed to link src → convert")
            return False
        if not vconvert.link(encoder):
            print("ERROR: Failed to link convert → encoder")
            return False
        if not encoder.link(parser):
            print("ERROR: Failed to link encoder → parser")
            return False
        if not parser.link(payloader):
            print("ERROR: Failed to link parser → payloader")
            return False
        if not payloader.link(sink):
            print("ERROR: Failed to link payloader → sink")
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

        print(f"✅ Sender started → {self.args.host}:{self.args.rtp_port}")
        print(f"   Source: {self.args.source}")
        print(f"   Bitrate: {self.args.bitrate} kbps")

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
        print("\n🛑 Sender stopped")

    def _stats_loop(self):
        time.sleep(2)
        while self.running:
            time.sleep(3)
            try:
                encoder = self.pipeline.get_by_name('encoder')
                if encoder:
                    # Just print that we're alive
                    print(f"📊 Sender running... bitrate={self.args.bitrate} kbps")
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
    parser = argparse.ArgumentParser(description='H.264 + GCC Video Sender')
    parser.add_argument('--source', default='test')
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--rtp-port', type=int, default=5004)
    parser.add_argument('--bitrate', type=int, default=2000)
    parser.add_argument('--keyframe-interval', type=int, default=60)
    parser.add_argument('--encoder-preset', default='ultrafast')
    parser.add_argument('--encoder-threads', type=int, default=2)
    parser.add_argument('--mtu', type=int, default=1400)
    parser.add_argument('--test-pattern', default='ball')
    return parser.parse_args()


if __name__ == '__main__':
    args = parse_args()
    sender = GCCSender(args)
    signal.signal(signal.SIGINT, lambda s, f: sender.stop())
    signal.signal(signal.SIGTERM, lambda s, f: sender.stop())
    sender.start()
