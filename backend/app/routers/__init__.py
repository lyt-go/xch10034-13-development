"""业务路由汇总：所有模块共用一套资源路由，由领域服务完成分派。

reporting 路由器承载分县批量交卷的固定路径（/api/reporting/*），
必须排在 resource 的动态 /api/{module} 路由之前注册，避免路径被抢先匹配。
"""
from __future__ import annotations

from app.routers import reporting, resource

ROUTERS = [reporting, resource]
