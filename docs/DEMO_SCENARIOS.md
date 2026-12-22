# OpsPilot AI — Demo Scenarios

## Scenario 1: SFTP Connection Failure

**Input Report:**
```
UC4 Report - Job Execution Summary
Job Name: PAYROLL_BATCH_RUN
Workflow: WF_PAYROLL_WEEKLY
Environment: PRODUCTION
Status: ENDED_NOT_OK
Start: 2026-12-15 03:00:00
End: 2026-12-15 03:12:45
Error: SFTP connection refused at 10.0.1.50:22
Connection timeout after 30 seconds
Retry 1/3: Failed
Retry 2/3: Failed
Retry 3/3: Failed
```

**Expected Classification:** SFTP_CONNECTION_FAILURE
**Expected Severity:** CRITICAL (production payroll job)
**Expected Runbook:** RB-002 (SFTP Connection Failure Recovery)

---

## Scenario 2: Missing Input File

**Input Report:**
```
UC4 Report - Job Execution Summary
Job Name: ETL_DAILY_LOAD
Workflow: WF_DATA_PIPELINE
Environment: STAGING
Status: ENDED_NOT_OK
Error: FileNotFoundError: /data/input/daily_feed_20261215.csv
Expected file not present at scheduled execution time
```

**Expected Classification:** MISSING_INPUT_FILE
**Expected Severity:** HIGH (ETL job)
**Expected Runbook:** RB-001 (Missing Input File Recovery)

---

## Scenario 3: PeopleSoft Application Engine Failure

**Input Report:**
```
UC4 Report - Job Execution Summary
Job Name: PS_GL_POSTING
Workflow: WF_FINANCE_CLOSE
Environment: PRODUCTION
Status: ENDED_NOT_OK
PeopleSoft AE Program: GL_JRNL_POST
Step: Step01.Section01
SQL Error: ORA-00001: unique constraint (SYSADM.PS_JRNL_HDR) violated
Rows Processed: 15,234 of 45,000
```

**Expected Classification:** PEOPLESOFT_AE_FAILURE
**Expected Severity:** CRITICAL (production finance job)
**Expected Runbook:** RB-006 (PeopleSoft AE Failure Recovery)

---

## Scenario 4: DNS Resolution Failure

**Input Report:**
```
UC4 Report
Job: API_HEALTH_CHECK
Environment: PRODUCTION
Status: ENDED_NOT_OK
Error: DNS resolution failed for api.vendor-service.com
getaddrinfo ENOTFOUND api.vendor-service.com
```

**Expected Classification:** DNS_RESOLUTION_FAILURE
**Expected Severity:** HIGH
**Expected Runbook:** RB-003 (DNS Resolution Failure Recovery)

---

## Scenario 5: Successful Job

**Input Report:**
```
UC4 Report - Job Execution Summary
Job Name: NIGHTLY_BACKUP
Workflow: WF_MAINTENANCE
Environment: PRODUCTION
Status: ENDED_OK
Start: 2026-12-15 02:00:00
End: 2026-12-15 02:35:12
Records: 1,250,000 processed
```

**Expected Classification:** SUCCESS
**Expected Severity:** INFORMATIONAL

---

## Scenario 6: Batch Correlation

Submit scenarios 1, 2, and 4 together via the batch endpoint, then run correlation analysis. Expected: temporal cluster linking the three failures with shared PRODUCTION environment.

---

## Demo Walkthrough

1. **Start the system**: `docker-compose up` or `uvicorn app.api.main:app`
2. **Open the dashboard**: Navigate to `http://localhost:8501`
3. **Investigate a report**: Use the "Investigate" page → "Paste Text" tab
4. **Review results**: Check the 6-tab results view (Summary, Evidence, Root Cause, Runbook, Feedback, JSON)
5. **Submit feedback**: Use the Feedback tab to ACCEPT, REJECT, MODIFY, or ESCALATE
6. **View correlations**: Run correlation from the Correlations page after multiple investigations
7. **Check alerts**: Review auto-generated alerts on the Alerts page
8. **Monitor metrics**: Visit the Metrics page for system health
