"""app/common/utils.py 单元测试：统一响应、分页、树构建、JWT、权限读取"""

from datetime import datetime, timedelta, timezone

import jwt
import pytest
from fastapi import HTTPException

from app.common import utils
from app.common.db import db


# ---------- 统一响应 ----------

def test_success_default_shape():
    assert utils.success() == {"code": 200, "success": True, "data": None, "message": "操作成功"}
    assert utils.success({"id": 1}, "创建成功") == {
        "code": 200, "success": True, "data": {"id": 1}, "message": "创建成功"
    }


def test_fail_default_and_custom_code():
    assert utils.fail() == {"code": 400, "success": False, "data": None, "message": "操作失败"}
    assert utils.fail("未登录", 401) == {
        "code": 401, "success": False, "data": None, "message": "未登录"
    }


# ---------- 分页与过滤 ----------

SAMPLE_ITEMS = [
    {"id": "1", "name": "张三", "status": "active", "age": 20},
    {"id": "2", "name": "李四", "status": "active", "age": 30},
    {"id": "3", "name": "张小明", "status": "inactive", "age": 25},
]


def test_paginate_default_and_string_coercion():
    result = utils.paginate(SAMPLE_ITEMS)
    assert result["total"] == 3
    assert result["current"] == 1
    assert result["pageSize"] == 20
    assert result["list"] == SAMPLE_ITEMS

    # 查询参数来自 URL 时是字符串，也应正确计算分页
    page2 = utils.paginate(SAMPLE_ITEMS, current="2", pageSize="1")
    assert page2["current"] == 2
    assert page2["pageSize"] == 1
    assert page2["list"] == [SAMPLE_ITEMS[1]]


def test_paginate_filters_string_contains_and_exact_value():
    by_name = utils.paginate(SAMPLE_ITEMS, name="小明", status="inactive")
    assert [item["id"] for item in by_name["list"]] == ["3"]
    assert by_name["total"] == 1

    by_age = utils.paginate(SAMPLE_ITEMS, age=30)
    assert [item["id"] for item in by_age["list"]] == ["2"]

    # 空字符串 / None 视为不过滤
    unfiltered = utils.paginate(SAMPLE_ITEMS, name="", status=None)
    assert unfiltered["total"] == 3


def test_paginate_does_not_mutate_source_list():
    original = list(SAMPLE_ITEMS)
    utils.paginate(SAMPLE_ITEMS, name="张")
    assert SAMPLE_ITEMS == original


# ---------- 分页参数与枚举校验 ----------

@pytest.mark.parametrize("name,value", [(name, value) for name in ("current", "pageSize")
    for value in (0, -1, "0", "-1", "bad", "1.2", "1_0", 1.5, None, True, [], {})])
def test_paginate_rejects_invalid_parameters_with_422(name, value):
    with pytest.raises(HTTPException) as exc:
        utils.paginate(SAMPLE_ITEMS, **{name: value})
    assert exc.value.status_code == 422


def test_paginate_page_size_maximum_keeps_analytics_compatible():
    assert utils.paginate(SAMPLE_ITEMS, pageSize="200")["pageSize"] == 200
    with pytest.raises(HTTPException) as exc:
        utils.paginate(SAMPLE_ITEMS, pageSize=201)
    assert exc.value.status_code == 422


@pytest.mark.parametrize("field,value,other", [("status", "active", "inactive"),
                                               ("role", "admin", "superadmin"),
                                               ("ext", "xls", "xlsx")])
def test_paginate_enum_filters_are_exact(field, value, other):
    items = [{"id": "1", field: value}, {"id": "2", field: other}]
    assert [item["id"] for item in utils.paginate(items, **{field: value})["list"]] == ["1"]


# ---------- 树构建 ----------

def test_build_dept_tree_nested_sorted_and_leaf_children_empty():
    departments = [
        {"id": "1", "name": "技术部", "parentId": "0", "sort": 2},
        {"id": "2", "name": "总公司", "parentId": None, "sort": 1},
        {"id": "3", "name": "前端组", "parentId": "1", "sort": 1},
        {"id": "4", "name": "后端组", "parentId": "1", "sort": 2},
    ]
    tree = utils.build_dept_tree(departments)
    assert [node["id"] for node in tree] == ["2"]
    assert tree[0]["children"] == []
    # 以 None 为根时，parentId="0" 的技术部不在树中
    assert tree[0]["name"] == "总公司"


def test_build_menu_tree_omits_empty_children_and_sorts():
    menus = [
        {"id": "1", "name": "系统管理", "parentId": None, "sort": 2},
        {"id": "2", "name": "仪表盘", "parentId": None, "sort": 1},
        {"id": "3", "name": "角色管理", "parentId": "1", "sort": 2},
        {"id": "4", "name": "权限管理", "parentId": "1", "sort": 1},
    ]
    tree = utils.build_menu_tree(menus)
    assert [node["name"] for node in tree] == ["仪表盘", "系统管理"]
    assert "children" not in tree[0]
    assert [child["name"] for child in tree[1]["children"]] == ["权限管理", "角色管理"]
    assert all("children" not in child for child in tree[1]["children"])


# ---------- JWT 与刷新令牌 ----------

def test_generate_and_verify_token_roundtrip():
    user = {"id": "1", "username": "admin", "role": "admin"}
    token = utils.generate_token(user)
    payload = utils.verify_token(token)
    assert payload["userId"] == "1"
    assert payload["username"] == "admin"
    assert payload["role"] == "admin"
    assert utils.verify_token("not-a-valid-token") is None


def test_expired_token_is_rejected():
    now = datetime.now(timezone.utc)
    token = jwt.encode({"userId": "1", "username": "admin", "role": "admin",
                        "iat": now - timedelta(seconds=10), "exp": now - timedelta(seconds=1)},
                       utils.JWT_SECRET, algorithm=utils.JWT_ALGORITHM)
    assert utils.verify_token(token) is None


def test_generate_refresh_token_stored_in_memory():
    user = {"id": "1", "username": "admin", "role": "admin"}
    token = utils.generate_refresh_token(user)
    try:
        assert db.refresh_tokens[token]["userId"] == "1"
        assert db.refresh_tokens[token]["username"] == "admin"
    finally:
        db.refresh_tokens.pop(token, None)


# ---------- 权限读取 ----------

def test_get_user_permissions_admin_gets_all_codes():
    all_codes = [item["code"] for item in db.permissions]
    assert utils.get_user_permissions("admin") == all_codes


def test_get_user_permissions_follows_role_config_and_unknown_role():
    editor_role = next(role for role in db.roles if role["name"] == "editor")
    assert utils.get_user_permissions("editor") == editor_role["permissions"]
    assert utils.get_user_permissions("no_such_role") == []
