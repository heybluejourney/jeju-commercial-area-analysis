# 서비스 명세 (SPEC.md)

## 1. 서비스 개요
- 목적: 농산물 시세를 조회하고 AI에게 질문한다
- 사용자 유형: 비회원, 회원, 관리자

## 2. 사용자 시나리오
1. 회원이 로그인한다
2. 품목을 검색해 최근 7일 시세를 본다
3. AI에게 "배추 가격 전망"을 묻는다

## 3. API
| 메서드 | 경로 | 설명 | 권한 |
|---|---|---|---|
| POST | /api/auth/login | 로그인 | 누구나 |
| GET | /api/prices?item=배추 | 시세 조회 | 회원 |
| POST | /api/chat | AI 질문 | 회원 |

## 4. 규칙과 제약
- 비밀번호는 8자 이상
- 없는 품목을 조회하면 404
- 로그인 없이 /api/chat을 부르면 401

## 5. 데이터
- users(id, email, password_hash)
- prices(id, item, date, price)