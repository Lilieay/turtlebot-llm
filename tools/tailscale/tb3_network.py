#!/usr/bin/env python3
"""Generate ROS 2 transport profiles; never edits OS networking or starts robots."""
import argparse
import ipaddress
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

HOME = Path.home()
CONFIG = HOME / '.config/tb3/network.json'
PROFILE = HOME / 'super_client_configuration_file.xml'
TS_NET = ipaddress.ip_network('100.64.0.0/10')
NS = 'http://www.eprosima.com/XMLSchemas/fastRTPS_Profiles'

def config():
    return json.loads(CONFIG.read_text()) if CONFIG.exists() else {'mode': 'lan'}

def mode():
    value = os.environ.get('TB3_NETWORK_MODE') or config().get('mode', 'lan')
    if value not in ('lan', 'tailscale'):
        raise RuntimeError('Network mode must be lan or tailscale')
    return value

def ipv4(value, tailscale=False):
    addr = ipaddress.IPv4Address(value)
    if tailscale and addr not in TS_NET:
        raise RuntimeError('Expected a Tailscale IPv4 address in 100.64.0.0/10')
    return str(addr)

def tailscale_ip():
    try:
        state = json.loads(subprocess.check_output(['tailscale', 'status', '--json'], text=True, timeout=8))
        rows = json.loads(subprocess.check_output(['ip', '-j', '-4', 'addr', 'show'], text=True, timeout=5))
    except (FileNotFoundError, subprocess.SubprocessError) as exc:
        raise RuntimeError('Linux Tailscale must be installed, running and logged in on this machine (inside WSL for ROS in WSL).') from exc
    if state.get('BackendState') != 'Running':
        raise RuntimeError('Tailscale is not Running; log in before starting ROS')
    addresses = [a for a in state.get('Self', {}).get('TailscaleIPs', []) if ':' not in a]
    assigned = {a['local'] for row in rows for a in row.get('addr_info', [])}
    if len(addresses) != 1 or addresses[0] not in assigned:
        raise RuntimeError('No locally assigned Tailscale IPv4. Windows-only/userspace Tailscale cannot bind this ROS UDP profile.')
    return ipv4(addresses[0], tailscale=True)

def local_ip():
    if mode() == 'tailscale':
        return tailscale_ip()
    rows = json.loads(subprocess.check_output(['ip', '-j', '-4', 'addr', 'show', 'dev', os.getenv('TB3_VM_IFACE', 'ens33')], text=True))
    addresses = [a['local'] for row in rows for a in row.get('addr_info', []) if a.get('scope') == 'global']
    if len(addresses) != 1:
        raise RuntimeError('Expected one VM LAN IPv4 address')
    return ipv4(addresses[0])

def profile_xml(local, server, transport_mode):
    local = ipv4(local, transport_mode == 'tailscale')
    server = ipv4(server, transport_mode == 'tailscale')
    ET.register_namespace('', NS)
    root = ET.Element('dds')
    profiles = ET.SubElement(root, 'profiles', xmlns=NS)
    if transport_mode == 'tailscale':
        descriptors = ET.SubElement(profiles, 'transport_descriptors')
        td = ET.SubElement(descriptors, 'transport_descriptor')
        ET.SubElement(td, 'transport_id').text = 'tb3_tailscale_udp'
        ET.SubElement(td, 'type').text = 'UDPv4'
        # Fits Tailscale's 1280-byte MTU including IPv4+UDP headers.
        ET.SubElement(td, 'maxMessageSize').text = '1200'
        whitelist = ET.SubElement(td, 'interfaceWhiteList')
        ET.SubElement(whitelist, 'address').text = local
    participant = ET.SubElement(profiles, 'participant', profile_name='tb3_super_client', is_default_profile='true')
    rtps = ET.SubElement(participant, 'rtps')
    if transport_mode == 'tailscale':
        transports = ET.SubElement(rtps, 'userTransports')
        ET.SubElement(transports, 'transport_id').text = 'tb3_tailscale_udp'
        ET.SubElement(rtps, 'useBuiltinTransports').text = 'false'
    builtin = ET.SubElement(rtps, 'builtin')
    discovery = ET.SubElement(builtin, 'discovery_config')
    ET.SubElement(discovery, 'discoveryProtocol').text = 'SUPER_CLIENT'
    servers = ET.SubElement(discovery, 'discoveryServersList')
    remote = ET.SubElement(servers, 'RemoteServer', prefix='44.53.00.5f.45.50.52.4f.53.49.4d.41')
    udp = ET.SubElement(ET.SubElement(ET.SubElement(remote, 'metatrafficUnicastLocatorList'), 'locator'), 'udpv4')
    ET.SubElement(udp, 'address').text = server
    ET.SubElement(udp, 'port').text = '11811'
    ET.indent(root)
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding='unicode') + '\n'

def server_addresses(path):
    root = ET.parse(path).getroot()
    return [n.text for r in root.iter() if r.tag.split('}')[-1] == 'RemoteServer' for n in r.iter() if n.tag.split('}')[-1] == 'address']

def write_if_changed(path, text):
    path = Path(path)
    if path.exists() and path.read_text() == text:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        shutil.copy2(path, str(path) + '.before-network-' + str(time.time_ns()))
    temp = path.with_name(path.name + '.tmp-' + str(os.getpid()))
    temp.write_text(text)
    temp.replace(path)

def configure_vm(address=None):
    address = address or local_ip()
    write_if_changed(PROFILE, profile_xml(address, address, mode()))
    write_if_changed(HOME/'robot_endpoints.env', f'ROBOT_VM_IP={address}\nROS_DISCOVERY_SERVER={address}:11811\nVR_WS_URL=ws://{address}:8765\n')

def environment(role):
    cfg = config()
    selected = mode()
    address = local_ip() if role == 'vm' else (tailscale_ip() if selected == 'tailscale' else None)
    server = address if role == 'vm' else ipv4(cfg['server_ip'], selected == 'tailscale')
    profile = PROFILE if role == 'vm' else HOME/'.config/tb3/ros_profile.xml'
    if not profile.exists() or server_addresses(profile) != [server]:
        raise RuntimeError('DDS profile missing/stale; run turtlebot.sh start (VM) or synchronize from VM (Pi) first')
    if selected == 'tailscale' and profile.read_text() != profile_xml(address, server, selected):
        raise RuntimeError('Local Tailscale IP/profile changed; stop ROS and synchronize again')
    values = {'ROS_DOMAIN_ID':'30', 'RMW_IMPLEMENTATION':'rmw_fastrtps_cpp', 'ROS_AUTOMATIC_DISCOVERY_RANGE':'SUBNET',
              'ROS_DISCOVERY_SERVER':server+':11811', 'FASTRTPS_DEFAULT_PROFILES_FILE':str(profile),
              'FASTDDS_DEFAULT_PROFILES_FILE':str(profile), 'TURTLEBOT3_MODEL':'burger', 'LDS_MODEL':'LDS-02'}
    print('unset ROS_LOCALHOST_ONLY ROS_SUPER_CLIENT FASTDDS_BUILTIN_TRANSPORTS')
    for key, value in values.items():
        print('export '+key+'='+shlex.quote(value))

def main():
    p=argparse.ArgumentParser(description=__doc__);s=p.add_subparsers(dest='cmd',required=True)
    s.add_parser('ip')
    e=s.add_parser('env');e.add_argument('role',choices=['vm','pi','llm'])
    c=s.add_parser('llm');c.add_argument('--server',required=True)
    a=p.parse_args()
    if a.cmd=='ip':print(local_ip())
    elif a.cmd=='env':environment(a.role)
    else:
        server=ipv4(a.server,True);address=tailscale_ip()
        profile=HOME/'.config/tb3/ros_profile.xml'
        text=profile_xml(address,server,'tailscale')
        if not profile.exists() or profile.read_text()!=text:
            running=subprocess.run(['pgrep','-A','-f','[/]intent_node|[/]subtitle_node|[u]vicorn app.main:app|[b]ooth_web_bridge_node|[m]ock_robot'],capture_output=True,text=True)
            if running.returncode==0:
                raise RuntimeError('Stop existing LLM ROS nodes before changing their DDS profile; source again after stopping them')
        write_if_changed(profile,text)
        write_if_changed(CONFIG,json.dumps({'mode':'tailscale','server_ip':server},indent=2)+'\n')
        os.environ['TB3_NETWORK_MODE']='tailscale'
        environment('llm')

if __name__=='__main__':
    try:main()
    except (RuntimeError,ValueError,KeyError,OSError,subprocess.SubprocessError) as exc:
        print('[NETWORK ERROR] '+str(exc),file=sys.stderr);sys.exit(1)
