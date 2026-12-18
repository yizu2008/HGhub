# 代理入口自愈重绑的单元测试：首个监听 serve 返回（模拟挂后台被
# 冻结后 accept 循环死掉）后，线程应自动重绑并更新 proxyBase，
# 而不是把 localProxy 入口永久判死。
#
# 用法：python3 tests/test_proxy_rebind.py
import os
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
SIDECAR_DIR = os.path.dirname(HERE)
sys.path.insert(0, SIDECAR_DIR)
sys.path.insert(0, os.path.join(SIDECAR_DIR, "site-packages"))

import spider_server


class FakeServer:
    def __init__(self, port, die_immediately=False):
        self.server_address = ("127.0.0.1", port)
        self.die_immediately = die_immediately
        self.closed = False
        self.serving = threading.Event()

    def serve_forever(self):
        self.serving.set()
        if self.die_immediately:
            return
        # 第二个监听正常常驻，直到测试进程退出（daemon 线程）。
        threading.Event().wait()

    def server_close(self):
        self.closed = True


def main():
    servers = [FakeServer(9978, die_immediately=True), FakeServer(9978)]
    bound = []

    def fake_bind(host, ports, app):
        server = servers[len(bound)]
        bound.append((host, ports))
        return server

    spider_server.bind_server = fake_bind
    # 重绑间隔 1 秒是生产值，测试里等得起。
    first = spider_server.start_proxy_server()
    assert first is servers[0], "首绑应同步返回第一个监听"

    deadline = time.time() + 5
    while time.time() < deadline:
        if len(bound) >= 2 and servers[1].serving.is_set():
            break
        time.sleep(0.05)
    assert len(bound) >= 2, f"监听死后没有重绑：bound={bound}"
    assert bound[1][1] == (spider_server.PROXY_PORT, 0), f"重绑应先试原端口：{bound[1]}"
    assert servers[0].closed, "旧监听应先关闭再重绑"
    assert spider_server.proxy_base_url() == "http://127.0.0.1:9978", spider_server.proxy_base_url()
    assert spider_server._proxy_server is servers[1], "当前监听应换成重绑后的那个"
    print("PASS proxy listener rebinds after serve loop dies")


if __name__ == "__main__":
    main()
