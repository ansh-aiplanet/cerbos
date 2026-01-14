"""
Cerbos Permission-Aware AI Demo - FastAPI Backend

This backend demonstrates how to use Cerbos for permission-aware AI responses.
Salary data is filtered BEFORE it reaches the AI for unauthorized roles.
"""

import os
import httpx
from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel
from typing import Literal

app = FastAPI(title="Cerbos Permission-Aware AI Demo")

# Mount static files
app.mount("/static", StaticFiles(directory="static"), name="static")

# Cerbos URL - configurable via environment variable
CERBOS_URL = os.getenv("CERBOS_URL", "http://localhost:3592")

# In-memory employee data
EMPLOYEES = [
    {"id": 1, "uname": "Alice", "salary": 120000},
    {"id": 2, "uname": "Bob", "salary": 95000},
]


class ChatRequest(BaseModel):
    role: Literal["admin", "user"]
    message: str


class ChatResponse(BaseModel):
    response: str
    filtered_data: list[dict]
    allowed_actions: list[str]


async def check_permissions(role: str, resource_id: str, actions: list[str]) -> dict[str, bool]:
    """
    Check permissions with Cerbos for given actions on a resource.
    Returns a dict of action -> allowed (True/False).
    """
    payload = {
        "principal": {
            "id": f"{role}_user",
            "roles": [role],
        },
        "resources": [
            {
                "resource": {
                    "kind": "employee_record",
                    "id": resource_id,
                },
                "actions": actions,
            }
        ],
    }

    try:
        async with httpx.AsyncClient() as client:
            response = await client.post(
                f"{CERBOS_URL}/api/check/resources",
                json=payload,
                timeout=5.0,
            )
            response.raise_for_status()
            result = response.json()
            
            # Parse Cerbos response
            results = result.get("results", [])
            if results:
                actions_result = results[0].get("actions", {})
                return {
                    action: actions_result.get(action, "EFFECT_DENY") == "EFFECT_ALLOW"
                    for action in actions
                }
    except httpx.RequestError as e:
        print(f"Cerbos connection error: {e}")
        # Fail closed - deny all if Cerbos is unavailable
        return {action: False for action in actions}
    except Exception as e:
        print(f"Cerbos check error: {e}")
        return {action: False for action in actions}

    return {action: False for action in actions}


async def filter_employee_data(role: str) -> tuple[list[dict], list[str]]:
    """
    Filter employee data based on role permissions.
    Returns filtered data and list of allowed actions.
    """
    filtered_employees = []
    all_allowed_actions = set()

    for emp in EMPLOYEES:
        # Check permissions for this employee record
        permissions = await check_permissions(
            role=role,
            resource_id=str(emp["id"]),
            actions=["view_name", "view_salary"],
        )

        # Build filtered employee object based on allowed actions
        filtered_emp = {"id": emp["id"]}

        if permissions.get("view_name", False):
            filtered_emp["uname"] = emp["uname"]
            all_allowed_actions.add("view_name")

        if permissions.get("view_salary", False):
            filtered_emp["salary"] = emp["salary"]
            all_allowed_actions.add("view_salary")

        filtered_employees.append(filtered_emp)

    return filtered_employees, list(all_allowed_actions)


def generate_ai_response(message: str, filtered_data: list[dict], allowed_actions: list[str]) -> str:
    message_lower = message.lower()

    # Check what data is available
    has_salary = any("salary" in emp for emp in filtered_data)
    has_names = any("uname" in emp for emp in filtered_data)

    # Generate response based on query and available data
    if "salary" in message_lower or "salaries" in message_lower:
        if has_salary:
            salary_info = [f"{emp.get('uname', 'Unknown')}: ${emp.get('salary', 0):,}" for emp in filtered_data if "salary" in emp]
            return f"📊 **Employee Salaries:**\n" + "\n".join(f"• {info}" for info in salary_info)
        else:
            return "🔒 I don't have access to salary information. This data is restricted based on your permissions."

    elif "employee" in message_lower or "all" in message_lower or "show" in message_lower or "list" in message_lower:
        if has_names and has_salary:
            info = [f"{emp.get('uname', 'Unknown')} (Salary: ${emp.get('salary', 0):,})" for emp in filtered_data]
            return f"👥 **All Employee Information:**\n" + "\n".join(f"• {i}" for i in info)
        elif has_names:
            names = [emp.get("uname", "Unknown") for emp in filtered_data if "uname" in emp]
            return f"👥 **Employee Names:**\n" + "\n".join(f"• {name}" for name in names) + "\n\n🔒 *Salary information is restricted based on your permissions.*"
        else:
            return "🔒 I don't have access to any employee information based on your current permissions."

    elif "name" in message_lower:
        if has_names:
            names = [emp.get("uname", "Unknown") for emp in filtered_data if "uname" in emp]
            return f"👥 **Employee Names:**\n" + "\n".join(f"• {name}" for name in names)
        else:
            return "🔒 I don't have access to name information based on your permissions."

    else:
        # Generic response
        if has_names and has_salary:
            return f"I can help you with employee information. I have access to names and salaries for {len(filtered_data)} employees. Try asking 'Show all employees' or 'Show salaries'."
        elif has_names:
            return f"I can help you with employee names. I have access to {len(filtered_data)} employees. Note: Salary information is restricted. Try asking 'Show employee names'."
        else:
            return "I have limited access to employee data based on your permissions. Please try a specific query."


@app.get("/")
async def root():
    """Serve the frontend HTML page."""
    return FileResponse("static/index.html")


@app.post("/api/chat", response_model=ChatResponse)
async def chat(request: ChatRequest):
    # Step 1 & 2: Filter data based on Cerbos permissions
    filtered_data, allowed_actions = await filter_employee_data(request.role)

    # Step 3: Generate AI response using ONLY filtered data
    ai_response = generate_ai_response(request.message, filtered_data, allowed_actions)

    return ChatResponse(
        response=ai_response,
        filtered_data=filtered_data,
        allowed_actions=allowed_actions,
    )



if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=5000)
