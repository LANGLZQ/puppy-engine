# 示例节点脚本（文件版）：挂到金币节点上，上下浮动。
# 用法：python puppy_engine.py attach-script <关卡> <金币id> examples/scripts/coin_bob.py
# 或在关卡 JSON 里给节点写 "script_path": "scripts/coin_bob.py"。
# 钩子：ready() 装载后调用一次；process(delta) 每步调用；exit_tree() 结束时调用。
# 可用变量：node（本节点）、scene、session、get_node(path)、emit(信号, *参数)、log(msg)、math。
# 安全提醒：脚本在本进程运行、不是沙箱，只运行自己信任的代码。

base_y = node.y
t = 0.0


def ready():
    log("金币脚本 ready，base_y=" + str(base_y))


def process(delta):
    global t
    t += delta
    node.y = base_y + math.sin(t * 4) * 4


def exit_tree():
    log("金币脚本 exit_tree")
