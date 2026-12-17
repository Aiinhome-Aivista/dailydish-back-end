"""Admin LLM Configuration & Scenario Routing Controller for DailyDish."""
import time
from database.db import get_db_connection
from services.llm_service import clear_routing_cache, execute_provider_call

SCENARIO_METADATA = {
    "recipe_generation": {
        "label": "Recipe Generation",
        "description": "Generates AI-curated menu suggestions based on user ingredients and preferences."
    },
    "recipe_details": {
        "label": "Recipe Details & Nutrition",
        "description": "Generates detailed cooking steps, suitability analysis, and per-100g nutrition data."
    },
    "doctor_foody_chat": {
        "label": "Doctor Foody AI Chat",
        "description": "Powers interactive pantry chat, ingredient extraction, validation, and dish feasibility."
    },
    "cuisine_essentials": {
        "label": "Cuisine Essentials",
        "description": "Lists common spices and essential cooking items for a selected cuisine."
    },
    "image_prompt": {
        "label": "Recipe Image Prompt",
        "description": "Creates food photography prompts used to generate dish images."
    }
}


def _row_to_dict(row: dict) -> dict:
    api_key = row.get("api_key") or ""
    masked_key = ""
    if api_key:
        if len(api_key) > 8:
            masked_key = f"{api_key[:4]}••••••••{api_key[-4:]}"
        else:
            masked_key = "••••••••"

    created_at = row.get("created_at")
    updated_at = row.get("updated_at")
    return {
        "id": row["id"],
        "name": row["name"],
        "providerType": row["provider_type"],
        "modelName": row["model_name"],
        "baseUrl": row.get("base_url") or "",
        "apiKeyMasked": masked_key,
        "hasApiKey": bool(api_key),
        "timeoutSeconds": int(row.get("timeout_seconds") or 600),
        "isActive": bool(row.get("is_active")),
        "createdAt": created_at.isoformat() if hasattr(created_at, "isoformat") else created_at,
        "updatedAt": updated_at.isoformat() if hasattr(updated_at, "isoformat") else updated_at,
    }


def get_llm_configs_controller():
    conn = None
    try:
        conn = get_db_connection()
        if not conn:
            return {"status": "error", "message": "Database connection failed"}, 500
        cursor = conn.cursor(dictionary=True)
        cursor.execute("SELECT * FROM llm_config ORDER BY id ASC")
        rows = cursor.fetchall()
        cursor.close()
        return {"status": "success", "configs": [_row_to_dict(r) for r in rows]}, 200
    except Exception as e:
        return {"status": "error", "message": str(e)}, 500
    finally:
        if conn and conn.is_connected():
            conn.close()


def create_llm_config_controller(payload: dict):
    payload = payload or {}
    name = str(payload.get("name") or payload.get("displayTitle") or "").strip()
    provider_type = str(payload.get("providerType") or payload.get("providerName") or "gemini").strip().lower()
    model_name = str(payload.get("modelName") or "").strip()
    base_url = str(payload.get("baseUrl") or "").strip() or None
    api_key = str(payload.get("apiKey") or "").strip() or None
    timeout_seconds = int(payload.get("timeoutSeconds") or payload.get("timeout_seconds") or 600)
    is_active = 1 if payload.get("isActive", True) else 0

    if not model_name:
        return {"status": "error", "message": "Model Name is required (e.g. gemini-2.5-flash, mistral:latest, gpt-4o)."}, 400
    if not name:
        name = f"{provider_type.capitalize()} ({model_name})"

    conn = None
    try:
        conn = get_db_connection()
        if not conn:
            return {"status": "error", "message": "Database connection failed"}, 500
        cursor = conn.cursor(dictionary=True)

        if is_active:
            cursor.execute("UPDATE llm_config SET is_active = 0")

        cursor.execute(
            """
            INSERT INTO llm_config (name, provider_type, model_name, base_url, api_key, timeout_seconds, is_active)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            """,
            (name, provider_type, model_name, base_url, api_key, timeout_seconds, is_active),
        )
        conn.commit()
        new_id = cursor.lastrowid
        cursor.execute("SELECT * FROM llm_config WHERE id = %s", (new_id,))
        row = cursor.fetchone()
        cursor.close()
        clear_routing_cache()

        return {
            "status": "success",
            "message": f"LLM provider '{name}' added successfully.",
            "config": _row_to_dict(row),
        }, 201
    except Exception as e:
        return {"status": "error", "message": str(e)}, 500
    finally:
        if conn and conn.is_connected():
            conn.close()


def update_llm_config_controller(config_id: int, payload: dict):
    payload = payload or {}
    conn = None
    try:
        conn = get_db_connection()
        if not conn:
            return {"status": "error", "message": "Database connection failed"}, 500
        cursor = conn.cursor(dictionary=True)

        cursor.execute("SELECT * FROM llm_config WHERE id = %s", (int(config_id),))
        existing = cursor.fetchone()
        if not existing:
            cursor.close()
            return {"status": "error", "message": "LLM Configuration not found"}, 404

        name = str(payload.get("name") or payload.get("displayTitle") or existing["name"]).strip()
        provider_type = str(payload.get("providerType") or payload.get("providerName") or existing["provider_type"]).strip().lower()
        model_name = str(payload.get("modelName") if "modelName" in payload else existing["model_name"]).strip()
        base_url = (str(payload.get("baseUrl") or "").strip() or None) if "baseUrl" in payload else existing["base_url"]
        # Only overwrite the stored key when a new, non-empty key is submitted.
        submitted_key = str(payload.get("apiKey") or "").strip()
        api_key = submitted_key if submitted_key else existing["api_key"]
        timeout_seconds = int(payload.get("timeoutSeconds") or payload.get("timeout_seconds") or existing["timeout_seconds"] or 600)
        is_active = (1 if payload["isActive"] else 0) if "isActive" in payload else existing["is_active"]

        cursor.execute(
            """
            UPDATE llm_config
            SET name = %s, provider_type = %s, model_name = %s, base_url = %s,
                api_key = %s, timeout_seconds = %s, is_active = %s
            WHERE id = %s
            """,
            (name, provider_type, model_name, base_url, api_key, timeout_seconds, is_active, int(config_id)),
        )
        conn.commit()
        cursor.execute("SELECT * FROM llm_config WHERE id = %s", (int(config_id),))
        updated = cursor.fetchone()
        cursor.close()
        clear_routing_cache()

        return {
            "status": "success",
            "message": "LLM Configuration updated successfully.",
            "config": _row_to_dict(updated),
        }, 200
    except Exception as e:
        return {"status": "error", "message": str(e)}, 500
    finally:
        if conn and conn.is_connected():
            conn.close()


def set_active_llm_config_controller(config_id: int):
    conn = None
    try:
        conn = get_db_connection()
        if not conn:
            return {"status": "error", "message": "Database connection failed"}, 500
        cursor = conn.cursor(dictionary=True)

        cursor.execute("SELECT * FROM llm_config WHERE id = %s", (int(config_id),))
        existing = cursor.fetchone()
        if not existing:
            cursor.close()
            return {"status": "error", "message": "LLM Configuration not found"}, 404

        cursor.execute("UPDATE llm_config SET is_active = 1 WHERE id = %s", (int(config_id),))
        conn.commit()
        cursor.execute("SELECT * FROM llm_config WHERE id = %s", (int(config_id),))
        updated = cursor.fetchone()
        cursor.close()
        clear_routing_cache()

        return {
            "status": "success",
            "message": f"'{updated['name']}' is now Active.",
            "config": _row_to_dict(updated),
        }, 200
    except Exception as e:
        return {"status": "error", "message": str(e)}, 500
    finally:
        if conn and conn.is_connected():
            conn.close()


def delete_llm_config_controller(config_id: int):
    conn = None
    try:
        conn = get_db_connection()
        if not conn:
            return {"status": "error", "message": "Database connection failed"}, 500
        cursor = conn.cursor(dictionary=True)

        cursor.execute("SELECT * FROM llm_config WHERE id = %s", (int(config_id),))
        existing = cursor.fetchone()
        if not existing:
            cursor.close()
            return {"status": "error", "message": "LLM Configuration not found"}, 404

        cursor.execute("SELECT COUNT(*) AS cnt FROM llm_config")
        count = cursor.fetchone()["cnt"]
        if count <= 1:
            cursor.close()
            return {"status": "error", "message": "Cannot delete the only remaining LLM provider."}, 400

        cursor.execute("DELETE FROM llm_config WHERE id = %s", (int(config_id),))
        conn.commit()
        cursor.close()
        clear_routing_cache()

        return {"status": "success", "message": f"LLM Configuration '{existing['name']}' deleted successfully."}, 200
    except Exception as e:
        return {"status": "error", "message": str(e)}, 500
    finally:
        if conn and conn.is_connected():
            conn.close()


def test_llm_connection_controller(config_id: int):
    conn = None
    try:
        conn = get_db_connection()
        if not conn:
            return {"status": "error", "message": "Database connection failed"}, 500
        cursor = conn.cursor(dictionary=True)
        cursor.execute("SELECT * FROM llm_config WHERE id = %s", (int(config_id),))
        row = cursor.fetchone()
        cursor.close()
        if not row:
            return {"status": "error", "message": "LLM Configuration not found"}, 404

        cfg = {
            "id": row["id"],
            "name": row["name"],
            "provider": (row.get("provider_type") or "").lower().strip(),
            "base_url": row.get("base_url"),
            "api_key": row.get("api_key"),
            "model_name": row.get("model_name"),
            "timeout": int(row.get("timeout_seconds") or 60),
            "temperature": 0.1,
            "max_tokens": 50,
        }

        start_time = time.time()
        test_messages = [{"role": "user", "content": "Say 'OK' in one word."}]
        try:
            reply = execute_provider_call(cfg, test_messages, json_mode=False, temperature=0.1, max_tokens=50)
            elapsed_ms = round((time.time() - start_time) * 1000, 2)
            return {
                "status": "success",
                "success": True,
                "provider": row["provider_type"],
                "modelName": row["model_name"],
                "latencyMs": elapsed_ms,
                "message": f"Connection verified in {elapsed_ms}ms!",
                "response": (reply or "")[:200],
            }, 200
        except Exception as e:
            elapsed_ms = round((time.time() - start_time) * 1000, 2)
            err_str = str(e).lower()
            if "401" in err_str or "unauthorized" in err_str or "api key not valid" in err_str or "invalid api key" in err_str:
                short_msg = f"API Key is invalid or expired ({str(e)[:180]})."
            elif "429" in err_str or "quota" in err_str or "too many requests" in err_str:
                short_msg = "API quota exceeded."
            elif "404" in err_str or "not found" in err_str:
                short_msg = f"Invalid Model Name '{row['model_name']}' or API URL ({str(e)[:150]})."
            elif "405" in err_str or "method not allowed" in err_str:
                short_msg = "The provider API endpoint is incorrect (e.g. use /api/chat for Ollama)."
            elif "timeout" in err_str:
                short_msg = "Server took too long to respond."
            elif "connection refused" in err_str or "failed to establish" in err_str:
                short_msg = "The server is offline or unreachable."
            else:
                short_msg = str(e)[:220]

            return {
                "status": "error",
                "success": False,
                "provider": row["provider_type"],
                "modelName": row["model_name"],
                "latencyMs": elapsed_ms,
                "message": short_msg,
                "error": str(e),
            }, 400
    except Exception as e:
        return {"status": "error", "message": str(e)}, 500
    finally:
        if conn and conn.is_connected():
            conn.close()


def get_llm_scenarios_controller():
    conn = None
    try:
        conn = get_db_connection()
        if not conn:
            return {"status": "error", "message": "Database connection failed"}, 500
        cursor = conn.cursor(dictionary=True)
        cursor.execute("SELECT * FROM llm_config ORDER BY id ASC")
        providers = cursor.fetchall()
        provider_map = {p["id"]: p for p in providers}

        cursor.execute("SELECT * FROM llm_scenario_assignments ORDER BY id ASC")
        assignments = cursor.fetchall()
        assignment_map = {a["scenario"]: a for a in assignments}
        cursor.close()

        scenarios_out = []
        seen = set()

        # Always include all known DailyDish scenarios even if table is empty
        for key, meta in SCENARIO_METADATA.items():
            seen.add(key)
            a = assignment_map.get(key)
            p = provider_map.get(a["provider_id"]) if a else None
            scenarios_out.append({
                "id": a["id"] if a else None,
                "scenario": key,
                "label": meta["label"],
                "description": meta["description"],
                "providerId": a["provider_id"] if a else (providers[0]["id"] if providers else None),
                "providerName": p["name"] if p else "Unassigned",
                "providerType": p["provider_type"] if p else "unknown",
                "modelName": p["model_name"] if p else "unknown",
                "temperature": float(a["temperature"]) if a and a.get("temperature") is not None else 0.30,
                "maxTokens": int(a["max_tokens"]) if a and a.get("max_tokens") is not None else 2048,
            })

        # Also include any custom scenarios already stored in DB
        for key, a in assignment_map.items():
            if key in seen:
                continue
            p = provider_map.get(a["provider_id"])
            scenarios_out.append({
                "id": a["id"],
                "scenario": key,
                "label": key.replace("_", " ").title(),
                "description": "Custom AI scenario.",
                "providerId": a["provider_id"],
                "providerName": p["name"] if p else "Unassigned",
                "providerType": p["provider_type"] if p else "unknown",
                "modelName": p["model_name"] if p else "unknown",
                "temperature": float(a["temperature"]) if a.get("temperature") is not None else 0.30,
                "maxTokens": int(a["max_tokens"]) if a.get("max_tokens") is not None else 2048,
            })

        return {
            "status": "success",
            "scenarios": scenarios_out,
            "providers": [_row_to_dict(p) for p in providers],
        }, 200
    except Exception as e:
        return {"status": "error", "message": str(e)}, 500
    finally:
        if conn and conn.is_connected():
            conn.close()


def update_llm_scenarios_controller(payload: dict):
    payload = payload or {}
    assignments_data = payload.get("assignments", [])
    if not assignments_data or not isinstance(assignments_data, list):
        return {"status": "error", "message": "assignments list is required in payload"}, 400

    conn = None
    try:
        conn = get_db_connection()
        if not conn:
            return {"status": "error", "message": "Database connection failed"}, 500
        cursor = conn.cursor(dictionary=True)

        updated_count = 0
        for item in assignments_data:
            scenario_key = str(item.get("scenario") or "").strip()
            provider_id = item.get("provider_id") or item.get("providerId")
            if not scenario_key or provider_id is None:
                continue

            cursor.execute("SELECT id FROM llm_config WHERE id = %s", (int(provider_id),))
            if not cursor.fetchone():
                continue

            temperature = float(item.get("temperature", 0.30)) if item.get("temperature") is not None else 0.30
            max_tokens = int(item.get("max_tokens") or item.get("maxTokens") or 2048)

            cursor.execute(
                """
                INSERT INTO llm_scenario_assignments (scenario, provider_id, temperature, max_tokens)
                VALUES (%s, %s, %s, %s)
                ON DUPLICATE KEY UPDATE
                    provider_id = VALUES(provider_id),
                    temperature = VALUES(temperature),
                    max_tokens = VALUES(max_tokens)
                """,
                (scenario_key, int(provider_id), temperature, max_tokens),
            )
            updated_count += 1

        conn.commit()
        cursor.close()
        clear_routing_cache()

        return {
            "status": "success",
            "message": f"Successfully updated {updated_count} scenario routing assignment(s).",
            "updatedCount": updated_count,
        }, 200
    except Exception as e:
        return {"status": "error", "message": str(e)}, 500
    finally:
        if conn and conn.is_connected():
            conn.close()
