FROM quay.io/centos/centos:stream9

# Install base tools
RUN dnf install -y epel-release && \
    dnf config-manager --set-enabled crb && \
    dnf install -y \
    gstreamer1 \
    gstreamer1-plugins-base \
    gstreamer1-plugins-good \
    gstreamer1-plugins-bad-free \
    gstreamer1-plugins-ugly-free \
    gstreamer1-libav \
    python3 \
    python3-gobject \
    gobject-introspection-devel \
    gcc \
    make \
    python3-devel && \
    dnf clean all

# Verify GStreamer installation
RUN gst-inspect-1.0 --version && \
    gst-inspect-1.0 x264enc && \
    gst-inspect-1.0 avdec_h264 && \
    gst-inspect-1.0 rtpbin

# Verify Python GI binding
RUN python3 -c "import gi; gi.require_version('Gst','1.0'); from gi.repository import Gst; print('Python GI OK')"

WORKDIR /app

# Copy project files
COPY gcc_controller.py sender.py receiver.py demo.py test.py test_integration.py utils.py ./

# Run tests
CMD ["python3", "test.py"]
