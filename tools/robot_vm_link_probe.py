#!/usr/bin/env python3
"""Read-only LLM-to-VM timing and discovery diagnostic; never sends a goal."""
import argparse
import json
import time
import statistics
import rclpy
from std_srvs.srv import Trigger
from rclpy.node import Node


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--samples',type=int,default=10)
    args=parser.parse_args()
    if not 1<=args.samples<=50:parser.error('--samples must be 1..50')
    rclpy.init();node=Node('read_only_robot_link_probe')
    client=node.create_client(Trigger,'/robot/navigation_outcome')
    try:
        start=time.monotonic()
        if not client.wait_for_service(timeout_sec=10):
            raise RuntimeError('VM outcome service not found; check Bridge version, domain, DDS and network')
        discovery=time.monotonic()-start;rows=[]
        for _ in range(args.samples):
            before=node.get_clock().now().nanoseconds;sent=time.monotonic()
            future=client.call_async(Trigger.Request())
            rclpy.spin_until_future_complete(node,future,timeout_sec=3)
            after=node.get_clock().now().nanoseconds
            if not future.done():
                client.remove_pending_request(future);future.cancel()
                raise RuntimeError('Read-only probe response timed out')
            snapshot=json.loads(future.result().message)
            remote=snapshot['stamp_ns']
            rows.append(dict(rtt_ms=(time.monotonic()-sent)*1000,
                             offset_low_ms=(remote-after)/1e6,
                             offset_high_ms=(remote-before)/1e6))
        best=min(rows,key=lambda row:row['rtt_ms'])
        print(json.dumps(dict(discovery_s=discovery,samples=len(rows),
              rtt_median_ms=statistics.median(row['rtt_ms'] for row in rows),
              best_clock_offset_bounds_ms=[best['offset_low_ms'],best['offset_high_ms']],
              navigation_state_publishers=node.count_publishers('/robot/navigation_state'),
              note='Positive clock offset means VM ahead of this client. No movement commands sent.'),indent=2))
    finally:
        node.destroy_node();rclpy.shutdown()

if __name__=='__main__':main()
