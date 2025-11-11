#!/usr/bin/env python3
import os
import sys
import subprocess
import shutil
import time
from pathlib import Path

class WireGuardSetup:
    def __init__(self):
        self.config_dir = Path("/etc/wireguard")
        self.interface = "wg0"
        self.config_file = self.config_dir / f"{self.interface}.conf"
        self.setup_flag = self.config_dir / ".setup_completed"
        self.is_container = self.check_container()
        self.distro = self.detect_distro()
        
    def detect_distro(self):
        """Detect Linux distribution"""
        try:
            with open("/etc/os-release", "r") as f:
                content = f.read().lower()
                if "ubuntu" in content or "debian" in content:
                    return "debian"
                elif "centos" in content or "rhel" in content or "fedora" in content:
                    return "redhat"
                elif "arch" in content:
                    return "arch"
                elif "alpine" in content:
                    return "alpine"
        except:
            pass
        return "unknown"
    
    def check_container(self):
        """Check if running in container"""
        if Path("/.dockerenv").exists():
            return True
        try:
            with open("/proc/1/cgroup", "r") as f:
                if "docker" in f.read() or "lxc" in f.read():
                    return True
        except:
            pass
        return False
    
    def run_command(self, cmd, shell=False, check=True):
        """Run shell command and return result"""
        try:
            if shell:
                result = subprocess.run(cmd, shell=True, capture_output=True, text=True)
            else:
                result = subprocess.run(cmd, capture_output=True, text=True)
            
            if check and result.returncode != 0:
                return False, result.stdout, result.stderr
            return result.returncode == 0, result.stdout, result.stderr
        except Exception as e:
            return False, "", str(e)
    
    def check_privileges(self):
        """Check if we have sufficient privileges"""
        success, _, _ = self.run_command("ip link add dummy0 type dummy 2>/dev/null && ip link delete dummy0", shell=True, check=False)
        return success
    
    def get_default_interface(self):
        """Get default network interface"""
        for cmd in ["ip route show default", "route -n"]:
            success, output, _ = self.run_command(cmd, shell=True, check=False)
            if success:
                for line in output.split('\n'):
                    if "dev" in line:
                        parts = line.split()
                        for i, part in enumerate(parts):
                            if part == "dev" and i + 1 < len(parts):
                                return parts[i + 1]
        return "eth0"
    
    def install_dependencies(self):
        """Install all required dependencies"""
        print("📦 Installing required dependencies...")
        
        # Check what's already installed
        required_tools = ["wg", "wg-quick", "qrencode", "curl", "iptables"]
        missing_tools = []
        
        for tool in required_tools:
            if not shutil.which(tool):
                missing_tools.append(tool)
        
        if not missing_tools:
            print("✅ All dependencies already installed")
            return True
        
        print(f"🔧 Missing tools: {', '.join(missing_tools)}")
        
        # Install based on distribution
        install_commands = {
            "debian": [
                "apt update -y",
                "apt install -y wireguard-tools qrencode curl iptables",
            ],
            "redhat": [
                "yum install -y epel-release 2>/dev/null || dnf install -y epel-release 2>/dev/null || true",
                "yum install -y wireguard-tools qrencode curl iptables 2>/dev/null || dnf install -y wireguard-tools qrencode curl iptables 2>/dev/null || true",
            ],
            "arch": [
                "pacman -Sy --noconfirm wireguard-tools qrencode curl iptables",
            ],
            "alpine": [
                "apk update",
                "apk add wireguard-tools qrencode curl iptables",
            ],
            "unknown": [
                "apt install -y wireguard-tools qrencode curl iptables 2>/dev/null || "
                "yum install -y wireguard-tools qrencode curl iptables 2>/dev/null || "
                "dnf install -y wireguard-tools qrencode curl iptables 2>/dev/null || "
                "apk add wireguard-tools qrencode curl iptables 2>/dev/null || "
                "echo 'Please install wireguard-tools manually'"
            ]
        }
        
        cmds = install_commands.get(self.distro, install_commands["unknown"])
        
        for cmd in cmds:
            print(f"  Running: {cmd}")
            success, stdout, stderr = self.run_command(cmd, shell=True, check=False)
            if not success:
                print(f"  ⚠️  Warning: {stderr}")
        
        # Verify installation
        all_installed = True
        for tool in missing_tools:
            if shutil.which(tool):
                print(f"  ✅ {tool} installed")
            else:
                print(f"  ❌ {tool} still missing")
                all_installed = False
        
        if all_installed:
            print("✅ All dependencies installed successfully")
            return True
        else:
            print("❌ Some dependencies failed to install")
            return False
    
    def check_wireguard_installed(self):
        """Check if WireGuard is properly installed"""
        if not shutil.which("wg"):
            print("❌ WireGuard tools not installed")
            return self.install_dependencies()
        return True
    
    def clean_setup(self):
        """Clean everything and start fresh"""
        print("🧹 Cleaning existing setup...")
        
        # Stop WireGuard if running
        self.run_command(f"wg-quick down {self.interface} 2>/dev/null || true", shell=True)
        time.sleep(2)
        
        # Remove all configs
        self.run_command("rm -rf /etc/wireguard/* 2>/dev/null || true", shell=True)
        
        # Create clean directory
        self.config_dir.mkdir(exist_ok=True)
        
        print("✅ Clean slate created")
    
    def generate_keys(self):
        """Generate server keys if they don't exist"""
        private_key_file = self.config_dir / "private.key"
        public_key_file = self.config_dir / "public.key"
        
        if private_key_file.exists() and public_key_file.exists():
            print("🔑 Server keys already exist")
            return True
        
        print("🔑 Generating server keys...")
        
        # Ensure WireGuard is installed
        if not self.check_wireguard_installed():
            return False
        
        # Generate private key
        success, private_key, error = self.run_command("wg genkey", shell=True)
        if not success:
            print(f"❌ Failed to generate private key: {error}")
            return False
        
        private_key = private_key.strip()
        private_key_file.write_text(private_key)
        private_key_file.chmod(0o600)
        
        # Generate public key
        success, public_key, error = self.run_command(f"echo '{private_key}' | wg pubkey", shell=True)
        if not success:
            print(f"❌ Failed to generate public key: {error}")
            return False
        
        public_key_file.write_text(public_key.strip())
        print("✅ Server keys generated")
        return True
    
    def detect_internet_interface(self):
        """Auto-detect which interface has internet access"""
        print("🔍 Detecting internet-connected interface...")
        
        # Test common interfaces
        interfaces = ["eth0", "ens3", "ens4", "ens5", "enp0s3", "enp0s4", "wlan0", "wlp2s0"]
        
        for iface in interfaces:
            # Check if interface exists
            success, _, _ = self.run_command(f"ip link show {iface} 2>/dev/null", shell=True, check=False)
            if success:
                print(f"  Testing interface: {iface}")
                # Test if interface has internet
                success, _, _ = self.run_command(f"ping -I {iface} -c 2 -W 1 1.1.1.1 2>/dev/null", shell=True, check=False)
                if success:
                    print(f"✅ Interface {iface} has internet access")
                    return iface
        
        # Fallback: get default route interface
        success, output, _ = self.run_command("ip route show default", shell=True, check=False)
        if success:
            for line in output.split('\n'):
                if "dev" in line:
                    parts = line.split()
                    for i, part in enumerate(parts):
                        if part == "dev" and i + 1 < len(parts):
                            iface = parts[i + 1]
                            print(f"📡 Using default route interface: {iface}")
                            return iface
        
        print("❌ Cannot detect internet interface, using eth0")
        return "eth0"
    
    def check_internet_connectivity(self):
        """Check if server has internet connectivity"""
        print("🌐 Checking server internet connectivity...")
        
        # Try multiple methods to check internet
        test_commands = [
            "ping -c 2 -W 3 1.1.1.1",
            "curl -s --connect-timeout 3 -I http://google.com",
            "wget -q --spider http://github.com",
            "nc -z -w 2 1.1.1.1 80"
        ]
        
        for cmd in test_commands:
            success, output, _ = self.run_command(cmd, shell=True, check=False)
            if success:
                print("✅ Server has internet connectivity")
                return True
        
        print("❌ Server has NO internet connectivity")
        return False
    
    def enable_ip_forwarding(self):
        """Enable IP forwarding with multiple methods"""
        print("🔄 Enabling IP forwarding...")
        
        methods = [
            "sysctl -w net.ipv4.ip_forward=1",
            "echo 1 > /proc/sys/net/ipv4/ip_forward",
            "echo 'net.ipv4.ip_forward=1' >> /etc/sysctl.conf",
        ]
        
        for method in methods:
            success, _, _ = self.run_command(method, shell=True, check=False)
            if success:
                print("✅ IP forwarding enabled")
                return True
        
        # Last resort: try to modify sysctl directly
        try:
            with open('/proc/sys/net/ipv4/ip_forward', 'w') as f:
                f.write('1')
            print("✅ IP forwarding enabled via direct write")
            return True
        except:
            print("❌ Cannot enable IP forwarding")
            return False
    
    def setup_nat_routing(self, internet_interface):
        """Setup NAT routing for client internet access"""
        print(f"🔧 Setting up NAT routing via {internet_interface}...")
        
        # Flush existing rules to avoid conflicts
        self.run_command("iptables -t nat -F 2>/dev/null || true", shell=True)
        self.run_command("iptables -F FORWARD 2>/dev/null || true", shell=True)
        
        # Essential NAT rules for internet sharing
        nat_rules = [
            # MASQUERADE outbound traffic from WireGuard
            f"iptables -t nat -A POSTROUTING -o {internet_interface} -j MASQUERADE",
            
            # Allow forwarding from WireGuard to internet
            f"iptables -A FORWARD -i {self.interface} -o {internet_interface} -j ACCEPT",
            
            # Allow established connections back to WireGuard
            f"iptables -A FORWARD -i {internet_interface} -o {self.interface} -m state --state RELATED,ESTABLISHED -j ACCEPT",
            
            # Allow traffic between WireGuard clients
            f"iptables -A FORWARD -i {self.interface} -o {self.interface} -j ACCEPT",
            
            # Allow WireGuard input
            f"iptables -A INPUT -p udp --dport 51820 -j ACCEPT",
            f"iptables -A INPUT -i {self.interface} -j ACCEPT",
        ]
        
        success_count = 0
        for rule in nat_rules:
            success, _, error = self.run_command(rule, shell=True, check=False)
            if success:
                success_count += 1
            else:
                print(f"⚠️  Failed: {error.strip()}")
        
        if success_count > 2:  # At least basic rules applied
            print("✅ NAT routing configured")
            return True
        else:
            print("❌ Limited NAT configuration (may need privileges)")
            return False
    
    def setup_port_forwarding(self, port_mappings):
        """Setup port forwarding for client services"""
        print("🔌 Setting up port forwarding...")
        
        if not self.check_privileges():
            print("❌ Need privileges for port forwarding")
            return False
        
        internet_interface = self.detect_internet_interface()
        
        for mapping in port_mappings:
            if ':' in mapping:
                # Format: external_port:internal_ip:internal_port
                parts = mapping.split(':')
                if len(parts) == 3:
                    external_port = parts[0]
                    internal_ip = parts[1]
                    internal_port = parts[2]
                    
                    print(f"  🔄 Forwarding port {external_port} → {internal_ip}:{internal_port}")
                    
                    # Port forwarding rules
                    rules = [
                        # Forward external port to internal client
                        f"iptables -t nat -A PREROUTING -i {internet_interface} -p tcp --dport {external_port} -j DNAT --to-destination {internal_ip}:{internal_port}",
                        f"iptables -t nat -A PREROUTING -i {internet_interface} -p udp --dport {external_port} -j DNAT --to-destination {internal_ip}:{internal_port}",
                        
                        # Allow forwarded traffic
                        f"iptables -A FORWARD -i {internet_interface} -o {self.interface} -p tcp --dport {internal_port} -d {internal_ip} -j ACCEPT",
                        f"iptables -A FORWARD -i {internet_interface} -o {self.interface} -p udp --dport {internal_port} -d {internal_ip} -j ACCEPT",
                        
                        # Masquerade return traffic
                        f"iptables -t nat -A POSTROUTING -o {self.interface} -p tcp --dport {internal_port} -d {internal_ip} -j MASQUERADE",
                        f"iptables -t nat -A POSTROUTING -o {self.interface} -p udp --dport {internal_port} -d {internal_ip} -j MASQUERADE",
                    ]
                    
                    for rule in rules:
                        success, _, error = self.run_command(rule, shell=True, check=False)
                        if not success:
                            print(f"    ⚠️  Failed: {error.strip()}")
            
            elif '-' in mapping:
                # Format: port_range:internal_ip (e.g., 8000-8010:10.0.0.2)
                parts = mapping.split(':')
                if len(parts) == 2:
                    port_range = parts[0]
                    internal_ip = parts[1]
                    
                    print(f"  🔄 Forwarding port range {port_range} → {internal_ip}")
                    
                    start_port, end_port = port_range.split('-')
                    
                    rules = [
                        f"iptables -t nat -A PREROUTING -i {internet_interface} -p tcp --dport {start_port}:{end_port} -j DNAT --to-destination {internal_ip}",
                        f"iptables -t nat -A PREROUTING -i {internet_interface} -p udp --dport {start_port}:{end_port} -j DNAT --to-destination {internal_ip}",
                        f"iptables -A FORWARD -i {internet_interface} -o {self.interface} -p tcp --dport {start_port}:{end_port} -d {internal_ip} -j ACCEPT",
                        f"iptables -A FORWARD -i {internet_interface} -o {self.interface} -p udp --dport {start_port}:{end_port} -d {internal_ip} -j ACCEPT",
                    ]
                    
                    for rule in rules:
                        success, _, error = self.run_command(rule, shell=True, check=False)
                        if not success:
                            print(f"    ⚠️  Failed: {error.strip()}")
            
            else:
                # Simple format: port:internal_ip (default to same port)
                parts = mapping.split(':')
                if len(parts) == 2:
                    port = parts[0]
                    internal_ip = parts[1]
                    
                    print(f"  🔄 Forwarding port {port} → {internal_ip}:{port}")
                    
                    rules = [
                        f"iptables -t nat -A PREROUTING -i {internet_interface} -p tcp --dport {port} -j DNAT --to-destination {internal_ip}:{port}",
                        f"iptables -t nat -A PREROUTING -i {internet_interface} -p udp --dport {port} -j DNAT --to-destination {internal_ip}:{port}",
                        f"iptables -A FORWARD -i {internet_interface} -o {self.interface} -p tcp --dport {port} -d {internal_ip} -j ACCEPT",
                        f"iptables -A FORWARD -i {internet_interface} -o {self.interface} -p udp --dport {port} -d {internal_ip} -j ACCEPT",
                    ]
                    
                    for rule in rules:
                        success, _, error = self.run_command(rule, shell=True, check=False)
                        if not success:
                            print(f"    ⚠️  Failed: {error.strip()}")
        
        print("✅ Port forwarding configured")
        return True
    
    def remove_port_forwarding(self, port_mappings):
        """Remove port forwarding rules"""
        print("🧹 Removing port forwarding...")
        
        if not self.check_privileges():
            print("❌ Need privileges to remove port forwarding")
            return False
        
        internet_interface = self.detect_internet_interface()
        
        for mapping in port_mappings:
            if ':' in mapping and mapping.count(':') == 2:
                # Format: external_port:internal_ip:internal_port
                parts = mapping.split(':')
                external_port = parts[0]
                internal_ip = parts[1]
                internal_port = parts[2]
                
                rules = [
                    f"iptables -t nat -D PREROUTING -i {internet_interface} -p tcp --dport {external_port} -j DNAT --to-destination {internal_ip}:{internal_port} 2>/dev/null || true",
                    f"iptables -t nat -D PREROUTING -i {internet_interface} -p udp --dport {external_port} -j DNAT --to-destination {internal_ip}:{internal_port} 2>/dev/null || true",
                    f"iptables -D FORWARD -i {internet_interface} -o {self.interface} -p tcp --dport {internal_port} -d {internal_ip} -j ACCEPT 2>/dev/null || true",
                    f"iptables -D FORWARD -i {internet_interface} -o {self.interface} -p udp --dport {internal_port} -d {internal_ip} -j ACCEPT 2>/dev/null || true",
                ]
                
                for rule in rules:
                    self.run_command(rule, shell=True, check=False)
            
            else:
                # Simple format
                parts = mapping.split(':')
                port = parts[0]
                internal_ip = parts[1] if len(parts) > 1 else None
                
                if internal_ip:
                    rules = [
                        f"iptables -t nat -D PREROUTING -i {internet_interface} -p tcp --dport {port} -j DNAT --to-destination {internal_ip}:{port} 2>/dev/null || true",
                        f"iptables -t nat -D PREROUTING -i {internet_interface} -p udp --dport {port} -j DNAT --to-destination {internal_ip}:{port} 2>/dev/null || true",
                        f"iptables -D FORWARD -i {internet_interface} -o {self.interface} -p tcp --dport {port} -d {internal_ip} -j ACCEPT 2>/dev/null || true",
                        f"iptables -D FORWARD -i {internet_interface} -o {self.interface} -p udp --dport {port} -d {internal_ip} -j ACCEPT 2>/dev/null || true",
                    ]
                else:
                    # Remove all rules for this port
                    rules = [
                        f"iptables -t nat -D PREROUTING -p tcp --dport {port} 2>/dev/null || true",
                        f"iptables -t nat -D PREROUTING -p udp --dport {port} 2>/dev/null || true",
                    ]
                
                for rule in rules:
                    self.run_command(rule, shell=True, check=False)
        
        print("✅ Port forwarding removed")
        return True
    
    def list_port_forwarding(self):
        """List current port forwarding rules"""
        print("📋 Current port forwarding rules:")
        
        if not self.check_privileges():
            print("❌ Need privileges to list port forwarding")
            return
        
        print("\nNAT PREROUTING Rules:")
        self.run_command("iptables -t nat -L PREROUTING -n --line-numbers", shell=True)
        
        print("\nFORWARD Rules:")
        self.run_command("iptables -L FORWARD -n --line-numbers", shell=True)
    
    def create_server_config(self, internet_interface):
        """Create server config with proper settings"""
        print("📄 Creating server configuration...")
        
        # Get server private key
        private_key_file = self.config_dir / "private.key"
        if not private_key_file.exists():
            print("❌ Private key not found")
            return False
            
        private_key = private_key_file.read_text().strip()
        server_ip = "10.0.0.1"
        
        config = f"""[Interface]
PrivateKey = {private_key}
Address = {server_ip}/24
ListenPort = 51820
SaveConfig = true

# NAT Configuration for Internet Access
PostUp = iptables -t nat -A POSTROUTING -o {internet_interface} -j MASQUERADE
PostUp = iptables -A FORWARD -i %i -o {internet_interface} -j ACCEPT
PostUp = iptables -A FORWARD -i {internet_interface} -o %i -m state --state RELATED,ESTABLISHED -j ACCEPT
PostUp = iptables -A FORWARD -i %i -o %i -j ACCEPT
PostUp = iptables -A INPUT -p udp --dport 51820 -j ACCEPT
PostUp = iptables -A INPUT -i %i -j ACCEPT
PostUp = sysctl -w net.ipv4.ip_forward=1
PostUp = echo 1 > /proc/sys/net/ipv4/ip_forward

PostDown = iptables -t nat -D POSTROUTING -o {internet_interface} -j MASQUERADE
PostDown = iptables -D FORWARD -i %i -o {internet_interface} -j ACCEPT
PostDown = iptables -D FORWARD -i {internet_interface} -o %i -m state --state RELATED,ESTABLISHED -j ACCEPT
PostDown = iptables -D FORWARD -i %i -o %i -j ACCEPT
PostDown = iptables -D INPUT -p udp --dport 51820 -j ACCEPT
PostDown = iptables -D INPUT -i %i -j ACCEPT

# Clients will be added below automatically
"""
        
        self.config_file.write_text(config)
        print("✅ Server configuration created")
        return True
    
    def start_wireguard(self):
        """Start WireGuard service"""
        print("🚀 Starting WireGuard...")
        
        if not self.check_privileges():
            print("❌ Insufficient privileges to start WireGuard")
            if self.is_container:
                print("\n🐳 For Docker containers, run with:")
                print("   --privileged --cap-add=NET_ADMIN --sysctl=net.ipv4.ip_forward=1")
            return False
        
        # Stop if already running
        self.run_command(f"wg-quick down {self.interface} 2>/dev/null || true", shell=True)
        time.sleep(2)
        
        # Start WireGuard
        success, output, error = self.run_command(f"wg-quick up {self.interface}", shell=True, check=False)
        
        if success:
            print("✅ WireGuard started successfully")
            
            # Test connectivity
            print("🔍 Testing server connectivity...")
            self.run_command("ping -c 2 1.1.1.1 2>/dev/null && echo '✅ Server has internet' || echo '❌ Server internet issue'", shell=True)
            
            # Show status
            print("📊 WireGuard status:")
            self.run_command("wg show", shell=True)
            
            return True
        else:
            print(f"❌ Failed to start WireGuard: {error}")
            return False
    
    def add_client(self, client_name, client_ip=None):
        """Add a new client with PROPER WireGuard config format"""
        print(f"👤 Adding client: {client_name}")
        
        # Check if WireGuard is installed
        if not self.check_wireguard_installed():
            print("❌ WireGuard not installed. Installing dependencies...")
            if not self.install_dependencies():
                return False
        
        # Check if setup is complete
        if not self.config_file.exists():
            print("❌ WireGuard not setup. Run --setup first.")
            return False
        
        # Auto-assign IP if not provided
        if not client_ip:
            # Count existing clients to determine next IP
            client_count = 0
            if self.config_file.exists():
                content = self.config_file.read_text()
                client_count = content.count("[Peer]")
            client_ip = f"10.0.0.{client_count + 2}"  # 10.0.0.1 is server
        
        print(f"📍 Assigning IP: {client_ip}")
        
        # Generate client keys
        print("🔑 Generating client keys...")
        success, client_private, error = self.run_command("wg genkey", shell=True)
        if not success:
            print(f"❌ Failed to generate client keys: {error}")
            return False
        
        client_private = client_private.strip()
        success, client_public, error = self.run_command(f"echo '{client_private}' | wg pubkey", shell=True)
        if not success:
            print(f"❌ Failed to generate client public key: {error}")
            return False
        
        client_public = client_public.strip()
        
        # Get server public key and external IP
        server_public_file = self.config_dir / "public.key"
        if not server_public_file.exists():
            print("❌ Server public key not found")
            return False
        
        server_public = server_public_file.read_text().strip()
        external_ip = self.get_external_ip()
        
        # Create CLEAN client config (WireGuard app compatible)
        client_config = f"""[Interface]
PrivateKey = {client_private}
Address = {client_ip}/32
DNS = 1.1.1.1,8.8.8.8

[Peer]
PublicKey = {server_public}
Endpoint = {external_ip}:51820
AllowedIPs = 0.0.0.0/0
PersistentKeepalive = 25
"""
        
        client_config_file = self.config_dir / f"{client_name}.conf"
        client_config_file.write_text(client_config)
        print(f"📁 Client config created: {client_config_file}")
        
        # Show the actual config content for debugging
        print("🔍 Client config content:")
        print("=" * 40)
        print(client_config)
        print("=" * 40)
        
        # Add client to server config (CLEAN format)
        print("📝 Adding client to server configuration...")
        peer_config = f"""[Peer]
PublicKey = {client_public}
AllowedIPs = {client_ip}/32
"""
        
        with open(self.config_file, 'a') as f:
            f.write(peer_config)
        
        # Generate QR code
        self.generate_qr_code(client_name, client_config_file)
        
        # Test config validity
        self.test_config_validity(client_config_file)
        
        # Restart WireGuard to apply changes
        if self.check_privileges():
            print("🔄 Restarting WireGuard to apply client configuration...")
            self.restart_wireguard()
        else:
            print("💡 Manual restart required:")
            print(f"   wg-quick down {self.interface} && wg-quick up {self.interface}")
        
        print(f"✅ Client '{client_name}' added successfully!")
        print(f"🌐 Server endpoint: {external_ip}:51820")
        print(f"📍 Client IP: {client_ip}")
        
        # Show import instructions
        self.show_client_import_instructions(client_name)
        
        return True
    
    def test_config_validity(self, config_file):
        """Test if the config file is valid using wg-quick"""
        print("🔍 Testing config validity...")
        
        if not self.check_privileges():
            print("⚠️  Cannot test config without privileges")
            return
        
        # Create a temporary interface to test the config
        test_interface = "wg-test-validity"
        test_config = self.config_dir / f"{test_interface}.conf"
        
        # Copy client config to test interface
        import shutil
        shutil.copy(config_file, test_config)
        
        # Try to bring up the test interface
        success, output, error = self.run_command(f"wg-quick up {test_interface}", shell=True, check=False)
        
        if success:
            print("✅ Config is VALID - WireGuard can load it")
            # Bring down the test interface
            self.run_command(f"wg-quick down {test_interface}", shell=True, check=False)
            # Remove test config
            test_config.unlink(missing_ok=True)
        else:
            print(f"❌ Config is INVALID: {error}")
            # Remove test config
            test_config.unlink(missing_ok=True)
    
    def get_external_ip(self):
        """Get external IP address"""
        for cmd in ["curl -4 -s ifconfig.me", "curl -4 -s icanhazip.com", "hostname -i"]:
            success, ip, _ = self.run_command(cmd, shell=True, check=False)
            if success and ip.strip():
                return ip.strip()
        return "YOUR_SERVER_IP"
    
    def generate_qr_code(self, client_name, config_file):
        """Generate QR code for client config"""
        print(f"📱 Generating QR code for {client_name}...")
        
        if shutil.which("qrencode"):
            # Use simpler command to avoid issues
            success, qr_output, error = self.run_command(f"cat {config_file} | qrencode -t ansiutf8", shell=True)
            if success:
                print("🔽 SCAN THIS QR CODE WITH WIREGUARD APP:")
                print("=" * 50)
                print(qr_output)
                print("=" * 50)
                print("🔼 SCAN THE QR CODE ABOVE")
            else:
                print(f"❌ QR code generation failed: {error}")
        else:
            print("ℹ️  Install 'qrencode' for QR code generation")
            print(f"💡 Config file: {config_file}")
    
    def show_client_import_instructions(self, client_name):
        """Show instructions for importing client config"""
        client_config_file = self.config_dir / f"{client_name}.conf"
        
        print(f"\n📱 IMPORT INSTRUCTIONS for {client_name}:")
        print("=" * 50)
        
        # Show manual import option
        print("🔧 MANUAL IMPORT (if QR code fails):")
        print("1. Copy the text below between === lines:")
        print("2. In WireGuard app: Tap '+' → 'Create from scratch'")
        print("3. Paste the text and save")
        print("\n" + "=" * 40)
        
        # Show the actual config content for manual copy
        if client_config_file.exists():
            content = client_config_file.read_text()
            print(content)
            print("=" * 40)
        
        print("\n📱 MOBILE APP STEPS:")
        print("1. Download 'WireGuard' from App Store/Play Store")
        print("2. Open app → Tap '+' → 'Scan from QR code'")
        print("3. Scan the QR code above")
        print("4. Name the tunnel (e.g., 'My VPN')")
        print("5. Tap 'Add Tunnel'")
        print("6. Tap the switch to connect")
        
        print("\n💻 DESKTOP APP STEPS:")
        print("1. Download WireGuard from https://www.wireguard.com/install/")
        print("2. Open WireGuard → Click 'Import tunnel(s) from file'")
        print(f"3. Select: {client_config_file}")
        print("4. Click 'Activate'")
        
        print("\n🌐 TEST CONNECTION:")
        print("1. Connect the tunnel")
        print("2. Visit: https://www.whatismyip.com/")
        print("3. Check if IP matches your server IP")
        print("4. Test browsing normally")
    
    def fix_internet_access(self):
        """Fix internet access for connected clients"""
        print("🔧 Fixing internet access for clients...")
        
        if not self.check_privileges():
            print("❌ Need privileges to fix internet access")
            return False
        
        internet_interface = self.detect_internet_interface()
        
        # Flush existing rules to avoid conflicts
        self.run_command("iptables -t nat -F", shell=True, check=False)
        self.run_command("iptables -F FORWARD", shell=True, check=False)
        
        # Essential NAT rules
        rules = [
            f"iptables -t nat -A POSTROUTING -o {internet_interface} -j MASQUERADE",
            f"iptables -A FORWARD -i {self.interface} -o {internet_interface} -j ACCEPT",
            f"iptables -A FORWARD -i {internet_interface} -o {self.interface} -m state --state RELATED,ESTABLISHED -j ACCEPT",
            f"iptables -A FORWARD -i {self.interface} -o {self.interface} -j ACCEPT",
        ]
        
        for rule in rules:
            success, _, stderr = self.run_command(rule, shell=True, check=False)
            if not success:
                print(f"⚠️  Failed: {stderr}")
        
        # Enable IP forwarding
        self.run_command("sysctl -w net.ipv4.ip_forward=1", shell=True, check=False)
        
        print("✅ Internet access should work now")
        print("💡 Restart WireGuard: sudo python3 setup.py --restart")
        
        return True
    
    def full_diagnosis(self):
        """Comprehensive diagnosis"""
        print("🔍 COMPREHENSIVE DIAGNOSIS")
        print("=" * 50)
        
        # Basic system info
        print(f"🏷️  Distribution: {self.distro}")
        print(f"🐳 Container: {self.is_container}")
        print(f"🔐 Privileges: {'✅ Full' if self.check_privileges() else '❌ Limited'}")
        
        # Check dependencies
        print(f"🔧 Dependencies: {'✅ Installed' if self.check_wireguard_installed() else '❌ Missing'}")
        
        # Network info
        internet_interface = self.detect_internet_interface()
        print(f"📡 Internet interface: {internet_interface}")
        
        # Check internet
        has_internet = self.check_internet_connectivity()
        print(f"🌐 Server internet: {'✅ Connected' if has_internet else '❌ No connection'}")
        
        # Check IP forwarding
        success, ip_forward, _ = self.run_command("cat /proc/sys/net/ipv4/ip_forward", shell=True, check=False)
        print(f"🔄 IP forwarding: {'✅ Enabled' if success and ip_forward.strip() == '1' else '❌ Disabled'}")
        
        # Check WireGuard status
        success, wg_status, _ = self.run_command("wg show 2>/dev/null", shell=True, check=False)
        print(f"🔗 WireGuard: {'✅ Running' if success and wg_status.strip() else '❌ Not running'}")
        
        # Check NAT rules
        if self.check_privileges():
            success, nat_rules, _ = self.run_command("iptables -t nat -L POSTROUTING -n 2>/dev/null", shell=True, check=False)
            if "MASQUERADE" in nat_rules:
                print(f"🔧 NAT: ✅ Configured")
            else:
                print(f"🔧 NAT: ❌ Not configured")
        else:
            print(f"🔧 NAT: ⚠️  Cannot check (need privileges)")
        
        # Check server config
        if self.config_file.exists():
            config_content = self.config_file.read_text()
            if "POSTROUTING" in config_content and "MASQUERADE" in config_content:
                print(f"📄 Config: ✅ NAT rules present")
            else:
                print(f"📄 Config: ❌ Missing NAT rules")
        else:
            print(f"📄 Config: ❌ Not found")
        
        print("\n💡 RECOMMENDATION: Run '--setup' to automatically install and configure everything")
    
    def setup_complete_system(self):
        """Complete setup from scratch"""
        print("🏗️ COMPLETE SYSTEM SETUP")
        print("=" * 50)
        
        # Clean existing setup
        self.clean_setup()
        
        # Step 1: Install dependencies
        if not self.install_dependencies():
            print("❌ Dependency installation failed")
            return False
        
        # Step 2: Create config directory
        self.config_dir.mkdir(exist_ok=True)
        
        # Step 3: Generate keys
        if not self.generate_keys():
            print("❌ Key generation failed")
            return False
        
        # Step 4: Check internet and detect interface
        if not self.check_internet_connectivity():
            print("❌ Server has no internet connectivity")
            return False
        
        internet_interface = self.detect_internet_interface()
        
        # Step 5: Enable IP forwarding
        self.enable_ip_forwarding()
        
        # Step 6: Create server config
        if not self.create_server_config(internet_interface):
            print("❌ Server config creation failed")
            return False
        
        # Step 7: Setup NAT routing if we have privileges
        if self.check_privileges():
            self.setup_nat_routing(internet_interface)
        
        # Step 8: Start WireGuard
        if self.check_privileges():
            self.start_wireguard()
        
        # Mark setup as completed
        self.setup_flag.touch()
        
        print("\n🎉 SETUP COMPLETED! You can now add clients with --add-client")
        return True

def main():
    if os.geteuid() != 0:
        print("❌ Run as root: sudo python3 setup.py")
        sys.exit(1)
    
    wg = WireGuardSetup()
    
    if len(sys.argv) > 1:
        if sys.argv[1] == "--setup":
            wg.setup_complete_system()
        elif sys.argv[1] == "--add-client" and len(sys.argv) > 2:
            client_name = sys.argv[2]
            if wg.add_client(client_name):
                print("\n💡 If QR code fails, use manual import instructions above")
        elif sys.argv[1] == "--port-forward" and len(sys.argv) > 2:
            port_mappings = sys.argv[2:]
            wg.setup_port_forwarding(port_mappings)
        elif sys.argv[1] == "--remove-port" and len(sys.argv) > 2:
            port_mappings = sys.argv[2:]
            wg.remove_port_forwarding(port_mappings)
        elif sys.argv[1] == "--list-ports":
            wg.list_port_forwarding()
        elif sys.argv[1] == "--diagnose":
            wg.full_diagnosis()
        elif sys.argv[1] == "--fix-internet":
            wg.fix_internet_access()
        elif sys.argv[1] == "--restart":
            wg.start_wireguard()
        elif sys.argv[1] == "--clean":
            wg.clean_setup()
            print("✅ Cleaned up everything")
        else:
            print("Usage: sudo python3 setup.py [options]")
            print("Options:")
            print("  --setup                     Complete system setup (RECOMMENDED)")
            print("  --add-client NAME           Add client")
            print("  --port-forward MAPPING...   Setup port forwarding")
            print("  --remove-port MAPPING...    Remove port forwarding")
            print("  --list-ports                List current port forwarding")
            print("  --diagnose                  Comprehensive diagnosis")
            print("  --fix-internet              Fix client internet access")
            print("  --restart                   Restart WireGuard")
            print("  --clean                     Clean everything")
            print("\nPort Forwarding Examples:")
            print("  --port-forward 80:10.0.0.2:80          # Port 80 → client:80")
            print("  --port-forward 8080:10.0.0.2           # Port 8080 → client:8080")
            print("  --port-forward 80:10.0.0.2:3000        # Port 80 → client:3000")
            print("  --port-forward 8000-8010:10.0.0.2      # Port range → client")
    else:
        print("🔧 WireGuard Auto-Setup with Port Forwarding")
        print("=" * 40)
        print("1. First run: sudo python3 setup.py --setup")
        print("2. Add client: sudo python3 setup.py --add-client phone")
        print("3. Port forward: sudo python3 setup.py --port-forward 80:10.0.0.2:80")
        print("4. If issues: sudo python3 setup.py --diagnose")

if __name__ == "__main__":
    main()