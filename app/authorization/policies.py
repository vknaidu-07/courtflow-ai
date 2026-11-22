ROLE_ACTIONS: dict[str, set[str]] = {
    "system_administrator": {"read", "administer"},
    "chief_administrative_officer": {"read", "analyse", "draft", "review", "administer"},
    "senior_superintendent": {"read", "analyse", "draft", "review"},
    "superintendent": {"read", "analyse", "draft", "review"},
    "senior_assistant": {"read", "analyse", "draft"},
    "junior_assistant": {"read", "analyse", "draft"},
    "record_assistant": {"read", "analyse", "draft"},
    "copyist": {"read", "draft"},
    "computer_staff": {"read", "analyse", "draft"},
}

CLASSIFICATION_RANK = {"INTERNAL": 1, "RESTRICTED": 2, "CONFIDENTIAL": 3}
