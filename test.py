#!/usr/bin/env python3
"""
Quick test script for H.264 + GCC video transmission system.

Tests:
1. GCC controller standalone (no GStreamer needed)
2. GStreamer pipeline availability
"""

import sys
import time


def test_gcc_controller():
    """Test GCC congestion controller standalone."""
    print("=" * 60)
    print("Test 1: GCC Controller (standalone)")
    print("=" * 60)

    from gcc_controller import GCCCongestionControl, FakeTransportCCReceiver

    gcc = GCCCongestionControl(
        initial_bitrate_kbps=2000,
        min_bitrate_kbps=200,
        max_bitrate_kbps=8000,
        ai_step_kbps=100,
        md_factor=0.85,
    )

    receiver = FakeTransportCCReceiver(loss_rate=0.0, delay_ms=10.0)

    results = []

    # Phase 1: Stable
    print("\n📍 Phase 1: Stable (10ms delay, 0% loss)")
    for i in range(50):
        receiver.record_send(i, time.time() * 1000, 1400)
        feedback = receiver.generate_feedback(count=20)
        bitrate = gcc.process_feedback(feedback)
        results.append(('stable', bitrate))

    final_stable = bitrate
    print(f"   Final bitrate: {final_stable} kbps")

    # Phase 2: Congestion
    print("\n📍 Phase 2: Congestion (50ms delay, 5% loss)")
    receiver.delay_ms = 50.0
    receiver.loss_rate = 0.05
    for i in range(50):
        receiver.record_send(50 + i, time.time() * 1000, 1400)
        feedback = receiver.generate_feedback(count=20)
        bitrate = gcc.process_feedback(feedback)
        results.append(('congestion', bitrate))

    final_congestion = bitrate
    print(f"   Final bitrate: {final_congestion} kbps")

    # Phase 3: Recovery
    print("\n📍 Phase 3: Recovery (10ms delay, 0% loss)")
    receiver.delay_ms = 10.0
    receiver.loss_rate = 0.0
    for i in range(50):
        receiver.record_send(100 + i, time.time() * 1000, 1400)
        feedback = receiver.generate_feedback(count=20)
        bitrate = gcc.process_feedback(feedback)
        results.append(('recovery', bitrate))

    final_recovery = bitrate
    print(f"   Final bitrate: {final_recovery} kbps")

    # Verify
    print("\n✅ Verification:")
    assert final_stable >= 500, f"Stable bitrate too low: {final_stable}"
    assert final_congestion < final_stable, f"Congestion didn't reduce bitrate: {final_congestion} >= {final_stable}"
    print(f"   Stable({final_stable}) > Congestion({final_congestion}): PASS")

    stats = gcc.get_stats()
    print(f"   Total increases: {stats['total_increases']}")
    print(f"   Total decreases: {stats['total_decreases']}")
    print(f"   Current state: {stats['state']}")

    return True


def test_gstreamer():
    """Test GStreamer availability and element existence."""
    print("\n" + "=" * 60)
    print("Test 2: GStreamer Elements")
    print("=" * 60)

    try:
        import gi
        gi.require_version('Gst', '1.0')
        from gi.repository import Gst
        Gst.init(None)
    except Exception as e:
        print(f"❌ GStreamer not available: {e}")
        print("   CentOS/RHEL: sudo dnf install gstreamer1 gstreamer1-plugins-base gstreamer1-plugins-good")
        print("   Ubuntu/Debian: sudo apt install gstreamer1.0-tools gstreamer1.0-plugins-base "
              "gstreamer1.0-plugins-good gstreamer1.0-plugins-bad gstreamer1.0-plugins-ugly")
        return False

    required_elements = [
        'x264enc', 'avdec_h264', 'rtph264pay', 'rtph264depay',
        'rtpbin', 'udpsrc', 'udpsink', 'videotestsrc',
        'videoconvert', 'h264parse', 'autovideosink',
    ]

    print("\n📦 Checking GStreamer elements:")
    all_ok = True
    for elem_name in required_elements:
        factory = Gst.ElementFactory.find(elem_name)
        status = "✅" if factory else "❌"
        if not factory:
            all_ok = False
        print(f"   {status} {elem_name}")

    if all_ok:
        print("\n✅ All required GStreamer elements available!")
    else:
        print("\n⚠️  Some elements missing. Install:")
        print("   CentOS/RHEL: sudo dnf install gstreamer1-plugins-bad-free gstreamer1-plugins-ugly-free")
        print("   Ubuntu/Debian: sudo apt install gstreamer1.0-plugins-bad gstreamer1.0-plugins-ugly")

    return all_ok


def main():
    print("🧪 H.264 + GCC Video Transmission System Tests")
    print("=" * 60)

    results = []

    # Test 1: GCC Controller
    try:
        r = test_gcc_controller()
        results.append(('GCC Controller', r))
    except Exception as e:
        print(f"❌ GCC Controller test failed: {e}")
        results.append(('GCC Controller', False))

    # Test 2: GStreamer
    try:
        r = test_gstreamer()
        results.append(('GStreamer', r))
    except Exception as e:
        print(f"❌ GStreamer test failed: {e}")
        results.append(('GStreamer', False))

    # Summary
    print("\n" + "=" * 60)
    print("📋 Test Summary")
    print("=" * 60)
    for name, passed in results:
        status = "✅ PASS" if passed else "❌ FAIL"
        print(f"   {status} {name}")
    print("=" * 60)

    all_passed = all(r for _, r in results)
    sys.exit(0 if all_passed else 1)


if __name__ == '__main__':
    main()
