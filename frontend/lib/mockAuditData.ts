import { AuditFinding } from '@/types/audit';

export const MOCK_AUDIT_SESSION_ID = 'SES-AUDIT-2026-904';
export const MOCK_ENVIRONMENT = 'Production VPC (Asia-South-1)';
export const MOCK_FRAMEWORK = 'NIST SP 800-53 / CIS Benchmarks v4.1';

export const MOCK_AUDIT_FINDINGS: AuditFinding[] = [
  {
    id: 'FND-CISCO-001',
    resourceName: 'R-CORE-01',
    resourceType: 'Router',
    vendor: 'Cisco IOS-XE',
    policyControl: 'CIS Cisco IOS 15 Benchmark §2.1.4',
    standard: 'NIST SP 800-53 AC-17 (Remote Access)',
    title: 'Unencrypted Telnet Management Service Enabled',
    detectedIssue: 'Telnet protocol is permitted on Virtual Terminal lines (VTY 0-15), transmitting administrative credentials in cleartext.',
    severity: 'CRITICAL',
    riskScore: 9.8,
    evidenceSnippet: `! Configuration captured from interface line vty
line vty 0 4
 transport input telnet ssh
 exec-timeout 15 0
line vty 5 15
 transport input all
 login local`,
    evidenceLanguage: 'cisco',
    aiExplanation:
      'Telnet transmits cleartext credentials and sensitive control commands across intermediate networks. Any compromised link or internal tapping point allows full administrative privilege interception. CIS standards mandate SSHv2 exclusively with RSA 3072+ or ECDSA keys.',
    remediationAction: 'Disable Telnet on all VTY lines, enforce SSH-only transport, and restrict access to the Admin Bastion subnet (10.240.10.0/24).',
    proposedConfigDiff: {
      before: `line vty 0 15\n transport input telnet ssh`,
      after: `line vty 0 15\n transport input ssh\n access-class ADMIN_MGMT_SUBNET in`,
    },
    impactAssessment: 'Low downtime risk. Active SSH sessions remain unaffected. Immediate closure of plaintext interception attack vector.',
  },
  {
    id: 'FND-FORTI-002',
    resourceName: 'FW-PROD-02',
    resourceType: 'Firewall',
    vendor: 'Fortinet FortiOS 7.4',
    policyControl: 'PCI-DSS v4.0 Req 1.3.1 & 1.4.3',
    standard: 'CIS Fortinet Benchmark §1.1.2',
    title: 'Public Interface Exposing Administrative Web & SSH Ports',
    detectedIssue: 'Administrative HTTPS (8443) and SSH (22) management access is bound to the external untrusted gateway interface (port1).',
    severity: 'HIGH',
    riskScore: 8.6,
    evidenceSnippet: `config system interface
    edit "port1"
        set vdom "root"
        set ip 198.51.100.2 255.255.255.0
        set allowaccess ping https ssh
        set type physical
        set role wan
    next
end`,
    evidenceLanguage: 'fortios',
    aiExplanation:
      'Exposing firewall administration endpoints directly to 0.0.0.0/0 invites continuous automated credential stuffing, zero-day CVE exploitation, and denial-of-service against the cryptographic inspection engine. Management interfaces must remain completely isolated from WAN boundaries.',
    remediationAction: 'Remove HTTPS and SSH flags from the WAN interface allowaccess directive. Enforce management exclusively over Out-of-Band (OOB) mgmt0 interface.',
    proposedConfigDiff: {
      before: `edit "port1"\n    set allowaccess ping https ssh`,
      after: `edit "port1"\n    set allowaccess ping`,
    },
    impactAssessment: 'Remote administrative connection over WAN will terminate immediately. Admins must connect via Corporate VPN / OOB console.',
  },
  {
    id: 'FND-JUNI-003',
    resourceName: 'SW-DIST-04',
    resourceType: 'Switch',
    vendor: 'Juniper Junos OS',
    policyControl: 'ISO/IEC 27001:2022 A.9.4.2 & CIS Junos §3.2',
    standard: 'NIST SP 800-53 IA-2 (Identification & Authentication)',
    title: 'Legacy SNMP v2c Configured with Write-Access Community String',
    detectedIssue: 'SNMP v2c agent is active with standard community string "private" granted read-write authority with unrestricted client ACLs.',
    severity: 'HIGH',
    riskScore: 8.2,
    evidenceSnippet: `snmp {
    community "public" {
        authorization read-only;
    }
    community "private" {
        authorization read-write;
        clients {
            0.0.0.0/0;
        }
    }
}`,
    evidenceLanguage: 'junos',
    aiExplanation:
      'SNMP v1 and v2c lack cryptographic authentication and payload encryption. The community string "private" acts as a plaintext administrative credential that enables malicious actors to modify interface states, alter VLAN allocations, or trigger device reboots via remote SNMP SET operations.',
    remediationAction: 'Deprecate SNMP v2c community strings entirely. Provision SNMPv3 USM with SHA-256 HMAC authentication and AES-128 CFB privacy.',
    proposedConfigDiff: {
      before: `delete snmp community private\ncommunity "public" { authorization read-only; }`,
      after: `set snmp v3 usm local-engine user sec-audit-monitor authentication-sha\nset snmp v3 usm local-engine user sec-audit-monitor privacy-aes128`,
    },
    impactAssessment: 'Monitoring collectors querying via SNMPv2 community strings will require credential updates to SNMPv3 credentials.',
  },
  {
    id: 'FND-AWS-004',
    resourceName: 'TF-AWS-SEC-01',
    resourceType: 'Cloud Infrastructure',
    vendor: 'AWS Terraform / VPC',
    policyControl: 'AWS Foundational Security Best Practices v1.0.0 [EC2.18]',
    standard: 'SOC 2 Type II CC6.6 & CC6.7',
    title: 'Security Group Permitting Unrestricted Public Ingress on SSH Port 22',
    detectedIssue: 'Terraform security group resource opens ingress port 22 directly to 0.0.0.0/0 instead of designated bastion or VPN gateway CIDR.',
    severity: 'MEDIUM',
    riskScore: 6.8,
    evidenceSnippet: `resource "aws_security_group_rule" "ingress_ssh_bastion" {
  type              = "ingress"
  from_port         = 22
  to_port           = 22
  protocol          = "tcp"
  cidr_blocks       = ["0.0.0.0/0"] # Non-compliant wild-card range
  security_group_id = aws_security_group.app_backend_sg.id
  description       = "Temporary dev SSH access"
}`,
    evidenceLanguage: 'hcl',
    aiExplanation:
      'Global 0.0.0.0/0 ingress on TCP 22 violates the principle of least privilege and triggers immediate CSPM alarms. Attackers continuously port-scan cloud ranges for vulnerable OpenSSH versions and misconfigured key pairs.',
    remediationAction: 'Replace wildcard 0.0.0.0/0 with corporate WireGuard Gateway IP 203.0.113.50/32 and attach AWS SSM Managed Policy for keyless session auditing.',
    proposedConfigDiff: {
      before: `cidr_blocks = ["0.0.0.0/0"]`,
      after: `cidr_blocks = ["203.0.113.50/32"] # Corp WireGuard Bastion`,
    },
    impactAssessment: 'Zero impact on production traffic. Direct SSH from unauthenticated external IPs will be dropped immediately at AWS Hyperplane boundary.',
  },
  {
    id: 'FND-PALO-005',
    resourceName: 'PA-EDGE-01',
    resourceType: 'Firewall',
    vendor: 'Palo Alto PAN-OS',
    policyControl: 'CIS Palo Alto Firewall 10 Benchmark §4.1',
    standard: 'NIST SP 800-53 AU-6 (Audit Review, Analysis & Reporting)',
    title: 'Inter-Zone Default-Deny Rule Lacks Forwarding to SIEM',
    detectedIssue: 'The implicit default deny security rule has logging at session end disabled, dropping traffic without an audit trail.',
    severity: 'LOW',
    riskScore: 4.5,
    evidenceSnippet: `set rulebase security rules "Default-Deny-All" action deny
set rulebase security rules "Default-Deny-All" log-start no
set rulebase security rules "Default-Deny-All" log-end no
set rulebase security rules "Default-Deny-All" disabled no`,
    evidenceLanguage: 'panos',
    aiExplanation:
      'Dropping unauthorized packets without generating audit events blinds the Security Operations Center (SOC) to reconnaissance activities, brute force port sweeps, and lateral movement probes. Regulatory mandates require immutable retention of denied connection attempts.',
    remediationAction: 'Enable log-end on the Default-Deny-All security rule and attach the centralized syslog forwarding profile "PRM-SIEM-PROD".',
    proposedConfigDiff: {
      before: `set rulebase security rules "Default-Deny-All" log-end no`,
      after: `set rulebase security rules "Default-Deny-All" log-end yes\nset rulebase security rules "Default-Deny-All" log-setting PRM-SIEM-PROD`,
    },
    impactAssessment: 'Slight increase in syslog forwarding bandwidth (<0.5 Mbps) to the primary SIEM cluster.',
  },
];
