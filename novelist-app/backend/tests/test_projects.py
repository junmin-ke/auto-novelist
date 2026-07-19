import asyncio


def test_project_crud(client):
  async def scenario():
    create_response = await client("POST",
        "/api/projects",
        json={"title": "测试小说", "genre": "悬疑推理", "total_chapters": 10},
    )
    assert create_response.status_code == 201
    project = create_response.json()
    project_id = project["id"]

    get_response = await client("GET", f"/api/projects/{project_id}")
    assert get_response.status_code == 200
    assert get_response.json()["title"] == "测试小说"

    update_response = await client("PUT",
        f"/api/projects/{project_id}", json={"title": "修改后的小说"}
    )
    assert update_response.status_code == 200
    assert update_response.json()["title"] == "修改后的小说"

    list_response = await client("GET", "/api/projects")
    assert list_response.status_code == 200
    assert list_response.json()[0]["completed_chapters"] == 0

    delete_response = await client("DELETE", f"/api/projects/{project_id}")
    assert delete_response.status_code == 204
    assert (await client("GET", f"/api/projects/{project_id}")).status_code == 404

  asyncio.run(scenario())


def test_project_validation_rejects_invalid_chapter_count(client):
  async def scenario():
    response = await client("POST",
        "/api/projects",
        json={"title": "无效项目", "genre": "悬疑", "total_chapters": 1},
    )
    assert response.status_code == 422

  asyncio.run(scenario())
