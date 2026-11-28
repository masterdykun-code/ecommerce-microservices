import re


def normalize_phone(value):
    if value is None:return None
    if not isinstance(value,str):raise ValueError("Invalid phone number")
    value=re.sub(r"[\s().-]","",value.strip())
    if not value:return None
    if value.startswith('00'):value='+'+value[2:]
    if re.fullmatch(r'0[0-9]{9}',value):value='+84'+value[1:]
    if not re.fullmatch(r'\+[1-9][0-9]{8,14}',value):raise ValueError("Invalid phone number; use a Vietnamese mobile number or an international country code")
    return value
