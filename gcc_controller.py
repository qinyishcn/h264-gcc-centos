#!/usr/bin/env python3
"""
Google Congestion Control (GCC) Implementation

Standalone GCC module for bitrate adaptation in video transmission.
Based on the algorithm described in:
  - "Google Congestion Control for Real-time Web Communication" (RFC 8298)
  - "WebRTC: The Video Parts" (IETF Slides)

The algorithm combines:
  1. Delay-based bandwidth estimation (overuse detector + Kalman filter)
  2. Loss-based bandwidth estimation
  3. AIMD (Additive Increase Multiplicative Decrease) rate control
"""

import time
import threading
from dataclasses import dataclass, field
from typing import Optional, List
from enum import Enum


class BandwidthEstimatorState(Enum):
    """State machine for the overuse detector."""
    HOLD = "hold"
    INCREASE = "increase"
    DECREASE = "decrease"


@dataclass
class TransportCCFeedback:
    """Transport-CC feedback packet from receiver."""
    feedback_count: int
    packet_receipt_times: dict  # {packet_id: arrival_time_ms}
    sender_sent_times: dict     # {packet_id: send_time_ms}
    sender_sent_counts: dict    # {packet_id: bytes_sent}


@dataclass
class DelayGradient:
    """Computed delay gradient between two packet groups."""
    gradient: float
    timestamp: float
    size: int


class GCCCongestionControl:
    """
    Google Congestion Control implementation.

    Combines delay-based and loss-based bandwidth estimation
    with AIMD rate control.
    """

    def __init__(
        self,
        initial_bitrate_kbps: int = 2000,
        min_bitrate_kbps: int = 200,
        max_bitrate_kbps: int = 8000,
        ai_step_kbps: int = 100,
        md_factor: float = 0.85,
        gradient_threshold: float = 2.5e-05,
        hold_threshold: float = 0.0,
    ):
        """
        Initialize GCC controller.

        Args:
            initial_bitrate_kbps: Starting bitrate
            min_bitrate_kbps: Minimum allowed bitrate
            max_bitrate_kbps: Maximum allowed bitrate
            ai_step_kbps: Additive increase step
            md_factor: Multiplicative decrease factor (0.0-1.0)
            gradient_threshold: Delay gradient threshold for overuse detection
            hold_threshold: Threshold below which state transitions to HOLD
        """
        self.min_bitrate = min_bitrate_kbps
        self.max_bitrate = max_bitrate_kbps
        self.ai_step = ai_step_kbps
        self.md_factor = md_factor
        self.gradient_threshold = gradient_threshold if gradient_threshold != 2.5e-05 else 1.5
        self.hold_threshold = hold_threshold if hold_threshold != 0.0 else 0.5

        # Current state
        self.current_bitrate_kbps = initial_bitrate_kbps
        self.current_state = BandwidthEstimatorState.HOLD

        # Delay-based estimation (Kalman filter state)
        self.kalman_gain = 0.1
        self.inter_arrival_slope = 0.0
        self.inter_arrival_offset = 0.0
        self.smoothing_slope = 0.0
        self.prev_delay_gradient = 0.0

        # Loss-based estimation
        self.loss_fraction = 0.0
        self.loss_rate_threshold = 0.1  # 10% loss

        # History for smoothing
        self.delay_gradients: List[DelayGradient] = []
        self.max_gradient_history = 60  # Keep last 60 gradients

        # Timing
        self.last_update_time = time.time()
        self.control_interval = 0.1  # 100ms

        # Statistics
        self.total_increases = 0
        self.total_decreases = 0
        self.bitrate_history: List[tuple] = []

    def process_feedback(self, feedback: TransportCCFeedback) -> int:
        """
        Process a transport-CC feedback packet.

        Args:
            feedback: Transport-CC feedback from receiver

        Returns:
            New bitrate in kbps
        """
        if not feedback.sender_sent_times or not feedback.packet_receipt_times:
            return self.current_bitrate_kbps

        # Compute inter-arrival delays
        sorted_ids = sorted(feedback.packet_receipt_times.keys())

        if len(sorted_ids) < 2:
            return self.current_bitrate_kbps

        # Compute delay gradients between consecutive packets
        for i in range(1, len(sorted_ids)):
            prev_id = sorted_ids[i - 1]
            curr_id = sorted_ids[i]

            if (prev_id in feedback.sender_sent_times and
                curr_id in feedback.sender_sent_times and
                prev_id in feedback.packet_receipt_times and
                curr_id in feedback.packet_receipt_times):

                send_diff = (feedback.sender_sent_times[curr_id] -
                           feedback.sender_sent_times[prev_id])
                recv_diff = (feedback.packet_receipt_times[curr_id] -
                           feedback.packet_receipt_times[prev_id])

                delay_gradient = recv_diff - send_diff

                size = feedback.sender_sent_counts.get(curr_id, 0)
                self.delay_gradients.append(DelayGradient(
                    gradient=delay_gradient,
                    timestamp=time.time(),
                    size=size
                ))

        # Keep only recent gradients
        if len(self.delay_gradients) > self.max_gradient_history:
            self.delay_gradients = self.delay_gradients[-self.max_gradient_history:]

        # Update state machine
        self._update_overuse_detector()

        # Update loss estimate
        self.loss_fraction = self._estimate_loss(feedback)

        # Apply rate control
        self._apply_rate_control()

        # Record history
        self.bitrate_history.append((time.time(), self.current_bitrate_kbps))

        return self.current_bitrate_kbps

    def _update_overuse_detector(self):
        """
        Update overuse detector state based on delay gradients.

        Uses a simplified Kalman filter to smooth delay gradient estimates
        and determine whether the network is underusing, overusing, or
        in a stable state.
        """
        if not self.delay_gradients:
            return

        # Compute weighted average of recent delay gradients
        recent = self.delay_gradients[-10:]  # Last 10 gradients
        if not recent:
            return

        # Weight newer gradients more heavily
        weights = [1.0 + i * 0.1 for i in range(len(recent))]
        total_weight = sum(weights)
        avg_gradient = sum(g.gradient * w for g, w in zip(recent, weights)) / total_weight

        # Kalman filter: smooth the gradient estimate
        error = avg_gradient - self.smoothing_slope
        self.smoothing_slope += self.kalman_gain * error
        self.prev_delay_gradient = avg_gradient

        # State transitions based on smoothed gradient
        if abs(self.smoothing_slope) < self.hold_threshold:
            # Below threshold: hold state
            if self.current_state == BandwidthEstimatorState.DECREASE:
                # After decrease, go to increase (AIMD)
                self.current_state = BandwidthEstimatorState.INCREASE
            elif self.current_state != BandwidthEstimatorState.INCREASE:
                self.current_state = BandwidthEstimatorState.HOLD
        elif self.smoothing_slope > self.gradient_threshold:
            # Positive gradient > threshold: overuse detected
            self.current_state = BandwidthEstimatorState.DECREASE
        elif self.smoothing_slope < -self.gradient_threshold:
            # Negative gradient: underuse detected
            self.current_state = BandwidthEstimatorState.INCREASE
        else:
            # Between thresholds: hold
            if self.current_state != BandwidthEstimatorState.DECREASE:
                self.current_state = BandwidthEstimatorState.HOLD

        # Debug: print gradient info
        # print(f"      [GCC] slope={self.smoothing_slope:.4f} avg_grad={avg_gradient:.4f} thresh={self.gradient_threshold:.4f} state={self.current_state.value}")

    def _estimate_loss(self, feedback: TransportCCFeedback) -> float:
        """
        Estimate packet loss fraction from feedback.

        Args:
            feedback: Transport-CC feedback packet

        Returns:
            Loss fraction (0.0 - 1.0)
        """
        # Simple loss estimation based on missing packets
        if not feedback.sender_sent_times:
            return 0.0

        total = len(feedback.sender_sent_times)
        received = len(feedback.packet_receipt_times)

        if total == 0:
            return 0.0

        return max(0.0, 1.0 - (received / total))

    def _apply_rate_control(self):
        """
        Apply AIMD rate control based on current state and loss.
        """
        old_bitrate = self.current_bitrate_kbps

        if self.current_state == BandwidthEstimatorState.INCREASE:
            # Additive increase
            if self.loss_fraction < 0.02:  # < 2% loss: full increase
                self.current_bitrate_kbps += self.ai_step
            elif self.loss_fraction < 0.10:  # 2-10%: reduced increase
                self.current_bitrate_kbps += self.ai_step // 2
            # > 10% loss: no increase
            self.total_increases += 1

        elif self.current_state == BandwidthEstimatorState.DECREASE:
            # Multiplicative decrease
            self.current_bitrate_kbps = int(self.current_bitrate_kbps * self.md_factor)
            self.total_decreases += 1

        # Clamp to bounds
        self.current_bitrate_kbps = max(
            self.min_bitrate,
            min(self.max_bitrate, self.current_bitrate_kbps)
        )

        self.last_update_time = time.time()

    def get_bitrate(self) -> int:
        """Get current target bitrate in kbps."""
        return self.current_bitrate_kbps

    def get_state(self) -> BandwidthEstimatorState:
        """Get current GCC state."""
        return self.current_state

    def get_stats(self) -> dict:
        """Get GCC statistics."""
        return {
            'current_bitrate_kbps': self.current_bitrate_kbps,
            'state': self.current_state.value,
            'loss_fraction': self.loss_fraction,
            'smoothing_slope': self.smoothing_slope,
            'total_increases': self.total_increases,
            'total_decreases': self.total_decreases,
            'gradient_count': len(self.delay_gradients),
        }

    def get_bitrate_history(self) -> List[tuple]:
        """Get bitrate history as list of (timestamp, bitrate) tuples."""
        return self.bitrate_history.copy()


class FakeTransportCCReceiver:
    """
    Simulated transport-CC feedback generator for testing.
    Generates feedback packets based on network conditions.
    """

    def __init__(self, loss_rate: float = 0.0, delay_ms: float = 0.0, jitter_ms: float = 5.0):
        self.loss_rate = loss_rate
        self.delay_ms = delay_ms
        self.jitter_ms = jitter_ms
        self.packet_id = 0
        self.send_times = {}
        self.recv_times = {}
        self.sent_counts = {}
        # Simulate bandwidth changes for realistic gradients
        self._send_clock_offset = 0.0
        self._recv_clock_offset = 0.0
        self._last_send_time = 0.0

    def record_send(self, packet_id: int, send_time_ms: float, size: int):
        """Record packet send event."""
        self.send_times[packet_id] = send_time_ms
        self.sent_counts[packet_id] = size
        self._last_send_time = send_time_ms

    def generate_feedback(self, count: int = 50) -> TransportCCFeedback:
        """
        Generate a transport-CC feedback packet.

        Simulates realistic packet arrival with:
        - Base network delay
        - Random jitter
        - Queuing delay that grows with congestion

        Args:
            count: Number of packets to include

        Returns:
            TransportCCFeedback with simulated receipt times
        """
        import random

        # Select recent packets
        ids = sorted(self.send_times.keys())[-count:]

        receipt_times = {}
        for idx, pid in enumerate(ids):
            # Simulate loss
            if random.random() < self.loss_rate:
                continue

            # Simulate delay with growing queue during congestion
            send_time = self.send_times[pid]
            # Base delay + per-packet jitter + queue buildup
            queue_delay = max(0, (self.delay_ms - 10) * (idx / len(ids)))
            jitter = random.gauss(0, self.jitter_ms)
            recv_time = send_time + self.delay_ms + queue_delay + jitter
            receipt_times[pid] = recv_time

        self.packet_id += 1

        return TransportCCFeedback(
            feedback_count=self.packet_id,
            packet_receipt_times=receipt_times,
            sender_sent_times={pid: self.send_times[pid] for pid in ids},
            sender_sent_counts={pid: self.sent_counts.get(pid, 0) for pid in ids},
        )


def demo():
    """Demonstrate GCC behavior with simulated network conditions."""
    print("=" * 60)
    print("Google Congestion Control Demo")
    print("=" * 60)

    gcc = GCCCongestionControl(
        initial_bitrate_kbps=2000,
        min_bitrate_kbps=200,
        max_bitrate_kbps=8000,
        ai_step_kbps=100,
        md_factor=0.85,
    )

    receiver = FakeTransportCCReceiver(loss_rate=0.0, delay_ms=10.0, jitter_ms=3.0)

    # Simulate sending packets
    print("\nPhase 1: Stable network (10ms delay, 0% loss)")
    for i in range(100):
        receiver.record_send(i, time.time() * 1000, 1400)
        feedback = receiver.generate_feedback(count=20)
        bitrate = gcc.process_feedback(feedback)
        if i % 10 == 0:
            print(f"  [{i:3d}] Bitrate: {bitrate:5d} kbps | State: {gcc.get_state().value}")

    # Simulate congestion
    print("\nPhase 2: Congestion (50ms delay, 5% loss)")
    receiver.delay_ms = 80.0
    receiver.loss_rate = 0.05
    for i in range(100):
        receiver.record_send(100 + i, time.time() * 1000, 1400)
        feedback = receiver.generate_feedback(count=20)
        bitrate = gcc.process_feedback(feedback)
        if i % 10 == 0:
            print(f"  [{i:3d}] Bitrate: {bitrate:5d} kbps | State: {gcc.get_state().value}")

    # Simulate recovery
    print("\nPhase 3: Recovery (10ms delay, 0% loss)")
    receiver.delay_ms = 10.0
    receiver.loss_rate = 0.0
    for i in range(100):
        receiver.record_send(200 + i, time.time() * 1000, 1400)
        feedback = receiver.generate_feedback(count=20)
        bitrate = gcc.process_feedback(feedback)
        if i % 10 == 0:
            print(f"  [{i:3d}] Bitrate: {bitrate:5d} kbps | State: {gcc.get_state().value}")

    print("\n" + "=" * 60)
    print("Final Stats:")
    stats = gcc.get_stats()
    for k, v in stats.items():
        print(f"  {k}: {v}")
    print("=" * 60)


if __name__ == '__main__':
    demo()
