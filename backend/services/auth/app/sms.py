"""SMS transport. Local testing is explicit and is never accepted in production."""
import os
import re

import requests
from fastapi import HTTPException


def backend():
    mode=os.getenv("SMS_BACKEND","disabled")
    if mode=="local" and os.getenv("APP_ENV","development")!="production":return mode
    if mode=="twilio":
        settings()
        return mode
    raise HTTPException(503,"Dịch vụ xác nhận số điện thoại chưa được cấu hình.")


def settings():
    account=os.getenv("TWILIO_ACCOUNT_SID","")
    token=os.getenv("TWILIO_AUTH_TOKEN","")
    service=os.getenv("TWILIO_VERIFY_SERVICE_SID","")
    if not re.fullmatch(r'AC[0-9a-fA-F]{32}',account) or not re.fullmatch(r'VA[0-9a-fA-F]{32}',service) or not token:
        raise HTTPException(503,"Dịch vụ gửi SMS chưa được cấu hình.")
    return account,token,service


def call(resource,data):
    account,token,service=settings()
    try:
        response=requests.post(f'https://verify.twilio.com/v2/Services/{service}/{resource}',auth=(account,token),data=data,timeout=(3,7))
    except requests.RequestException as error:
        raise HTTPException(503,"Chưa nhận được phản hồi từ dịch vụ SMS. Vui lòng thử lại.") from error
    if response.status_code==429:raise HTTPException(429,"Dịch vụ SMS đang giới hạn yêu cầu. Vui lòng thử lại sau.")
    if response.status_code==404 and resource=='VerificationCheck':raise HTTPException(400,"Mã SMS không hợp lệ hoặc đã hết hạn.")
    if response.status_code not in (200,201):raise HTTPException(503,"Chưa gửi hoặc xác nhận được SMS. Vui lòng thử lại.")
    try:
        result = response.json()
    except ValueError:
        raise HTTPException(502,"Dịch vụ SMS trả dữ liệu không hợp lệ.")
    if not isinstance(result,dict):
        raise HTTPException(502,"Dịch vụ SMS trả dữ liệu không hợp lệ.")
    return result


def send(phone):
    result=call('Verifications',{'To':phone,'Channel':'sms'})
    if result.get('to')!=phone or result.get('status')!='pending' or not re.fullmatch(r'VE[0-9a-fA-F]{32}',str(result.get('sid',''))):
        raise HTTPException(502,"Dịch vụ SMS chưa xác nhận yêu cầu gửi mã.")
    return result['sid']


def check(phone,reference,code):
    result=call('VerificationCheck',{'VerificationSid':reference,'Code':code})
    return result.get('status')=='approved' and result.get('to')==phone and result.get('sid')==reference
