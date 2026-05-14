#!/bin/bash
# H.264 + GCC Video Transmission System - CentOS/RHEL Installation
# Supports: CentOS 7, CentOS 8, CentOS 9, RHEL 7+, Rocky Linux, AlmaLinux

set -e

echo "========================================="
echo "H.264 + GCC Video System - CentOS Setup"
echo "========================================="

# Detect package manager
if command -v dnf &> /dev/null; then
    PKG_MGR="dnf"
elif command -v yum &> /dev/null; then
    PKG_MGR="yum"
else
    echo "ERROR: Neither dnf nor yum found. Are you on CentOS/RHEL?"
    exit 1
fi

echo "Using package manager: $PKG_MGR"

# Check if running as root
if [ "$EUID" -ne 0 ]; then
    echo "WARNING: Not running as root. Using sudo for package installation."
    SUDO="sudo"
else
    SUDO=""
fi

# Detect CentOS/RHEL version
if [ -f /etc/os-release ]; then
    . /etc/os-release
    OS_VERSION=$VERSION_ID
    OS_NAME=$ID
    echo "Detected: $OS_NAME $OS_VERSION"
else
    echo "WARNING: Cannot detect OS version. Assuming CentOS 8+."
    OS_VERSION="8"
    OS_NAME="centos"
fi

# Enable EPEL repository (needed for some GStreamer plugins)
echo ""
echo ">>> Installing EPEL repository..."
if [ "$OS_VERSION" = "7" ]; then
    $SUDO $PKG_MGR install -y epel-release
elif [ "$OS_VERSION" = "8" ] || [ "$OS_VERSION" = "9" ]; then
    $SUDO $PKG_MGR install -y epel-release
    # PowerTools/CRB repo for some packages
    if [ "$OS_VERSION" = "8" ]; then
        $SUDO $PKG_MGR config-manager --set-enabled PowerTools 2>/dev/null || true
    elif [ "$OS_VERSION" = "9" ]; then
        $SUDO $PKG_MGR config-manager --set-enabled crb 2>/dev/null || true
    fi
fi

# Install GStreamer core
echo ""
echo ">>> Installing GStreamer core..."
$SUDO $PKG_MGR install -y \
    gstreamer1 \
    gstreamer1-plugins-base \
    gstreamer1-plugins-good \
    gstreamer1-plugins-bad-free \
    gstreamer1-plugins-ugly-free \
    gstreamer1-libav \
    gstreamer1-plugins-good-gtk 2>/dev/null || \
$SUDO $PKG_MGR install -y \
    gstreamer1 \
    gstreamer1-plugins-base \
    gstreamer1-plugins-good \
    gstreamer1-plugins-bad-free \
    gstreamer1-plugins-ugly-free \
    gstreamer1-libav 2>/dev/null || {
    echo "WARNING: Some GStreamer packages may not be available."
    echo "Trying individual package installation..."
    for pkg in gstreamer1 gstreamer1-plugins-base gstreamer1-plugins-good; do
        $SUDO $PKG_MGR install -y $pkg 2>/dev/null || echo "  Skip: $pkg"
    done
}

# Install x264 encoder (may be in different repos)
echo ""
echo ">>> Installing x264 support..."
$SUDO $PKG_MGR install -y x264-libs x264-devel 2>/dev/null || \
$SUDO $PKG_MGR install -y gstreamer1-plugins-ugly 2>/dev/null || \
echo "  NOTE: x264 may need RPM Fusion repo for full support."

# Install Python 3 and GObject introspection
echo ""
echo ">>> Installing Python 3 + GI bindings..."
if [ "$OS_VERSION" = "7" ]; then
    # CentOS 7: Python 3.6 from SCL or EPEL
    $SUDO $PKG_MGR install -y python3 python3-gobject gobject-introspection-devel 2>/dev/null || {
        echo "  Trying python36 packages..."
        $SUDO $PKG_MGR install -y python36 python36-gobject 2>/dev/null || {
            echo "  ERROR: Python 3 not available. Install from SCL:"
            echo "    sudo yum install rh-python36 rh-python36-python-gobject"
        }
    }
else
    # CentOS 8+: Python 3.6+ from AppStream
    $SUDO $PKG_MGR install -y python3 python3-gobject gobject-introspection-devel
fi

# Install GStreamer Python bindings
echo ""
echo ">>> Installing GStreamer Python GI bindings..."
$SUDO $PKG_MGR install -y \
    gstreamer1-plugins-good-gtk 2>/dev/null || true
# The GI typelib is usually included with gstreamer1-plugins-base
# Verify it's available
python3 -c "import gi; gi.require_version('Gst','1.0'); from gi.repository import Gst; print('  ✅ GStreamer Python binding OK')" 2>/dev/null || {
    echo "  WARNING: GStreamer Python GI binding not found."
    echo "  Try: $SUDO $PKG_MGR install gstreamer1-plugins-base-devel"
}

# Install development tools (optional, for building from source)
echo ""
echo ">>> Installing optional development tools..."
$SUDO $PKG_MGR install -y \
    gcc \
    make \
    python3-devel \
    2>/dev/null || true

echo ""
echo "========================================="
echo "Installation complete!"
echo "========================================="
echo ""
echo "Verify installation:"
echo "  gst-inspect-1.0 x264enc"
echo "  gst-inspect-1.0 avdec_h264"
echo "  gst-inspect-1.0 rtpbin"
echo "  python3 -c \"import gi; gi.require_version('Gst','1.0'); from gi.repository import Gst; print('OK')\""
echo ""
echo "Run demo:"
echo "  python3 demo.py --duration 20"
