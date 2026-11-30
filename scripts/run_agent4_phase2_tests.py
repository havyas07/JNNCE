import urllib.request
import json

base_url = 'http://127.0.0.1:8000/api/v1/leads'

def post_json(endpoint, data):
    req = urllib.request.Request(
        f'{base_url}/{endpoint}',
        data=json.dumps(data).encode('utf-8'),
        headers={'Content-Type': 'application/json'}
    )
    with urllib.request.urlopen(req) as resp:
        return json.loads(resp.read().decode('utf-8'))

scenarios = [
    # 1. Bengaluru hospital with oncology specialization
    {
        'id': 'Scenario 1',
        'name': 'Bengaluru hospital with oncology specialization',
        'lead': {
            'organization_name': 'HCG Cancer Centre Bengaluru',
            'organization_type': 'Hospital',
            'city': 'Bengaluru',
            'state': 'Karnataka',
            'country': 'India',
            'services': ['Oncology', 'Radiation Therapy', 'Clinical Trials'],
            'departments': ['Surgical Oncology', 'Medical Oncology'],
            'classification': {
                'entity_type': 'Hospital',
                'entity_subtype': 'Quaternary Oncology Hospital',
                'confidence': 0.95,
                'reason': 'Specialized cancer hospital in Bengaluru',
                'evidence': ['HCG Cancer Centre']
            }
        }
    },
    # 2. Mumbai diagnostic laboratory
    {
        'id': 'Scenario 2',
        'name': 'Mumbai diagnostic laboratory',
        'lead': {
            'organization_name': 'Suburban Diagnostics Centre',
            'organization_type': 'Diagnostic Laboratory',
            'city': 'Mumbai',
            'state': 'Maharashtra',
            'country': 'India',
            'services': ['Pathology', 'Molecular Diagnostics', 'Genomics', 'Biochemistry'],
            'departments': ['Clinical Pathology', 'Molecular Biology'],
            'classification': {
                'entity_type': 'Diagnostic Laboratory',
                'entity_subtype': 'Diagnostic & Pathology Laboratory Chain',
                'confidence': 0.92,
                'reason': 'Major diagnostic laboratory chain in Mumbai',
                'evidence': ['Suburban Diagnostics Centre']
            }
        }
    },
    # 3. Lead with an unknown location
    {
        'id': 'Scenario 3',
        'name': 'Lead with an unknown location',
        'lead': {
            'organization_name': 'Apex Clinical Genomics Network',
            'organization_type': 'Diagnostic Laboratory',
            'city': None,
            'state': None,
            'country': 'India',
            'services': ['Genomics', 'Molecular Diagnostics', 'Sequencing'],
            'departments': ['Genomics Research'],
            'classification': {
                'entity_type': 'Diagnostic Laboratory',
                'entity_subtype': 'Genomics Laboratory',
                'confidence': 0.88,
                'reason': 'Genomics and molecular diagnostics center',
                'evidence': ['Apex Clinical Genomics']
            }
        }
    },
    # 4. Lead with unknown entity classification
    {
        'id': 'Scenario 4',
        'name': 'Lead with unknown entity classification',
        'lead': {
            'organization_name': 'Global Biotech Analytics',
            'organization_type': 'Unknown',
            'city': 'Bengaluru',
            'state': 'Karnataka',
            'country': 'India',
            'services': [],
            'departments': [],
            'classification': {
                'entity_type': 'Unknown',
                'entity_subtype': 'Unclassified Entity',
                'confidence': 0.25,
                'reason': 'Insufficient operational medical data',
                'evidence': []
            }
        }
    },
    # 5. Lead with poor location and expertise match
    {
        'id': 'Scenario 5',
        'name': 'Lead with poor location and expertise match',
        'lead': {
            'organization_name': 'Ladakh Himalayan Agritech & Herbs',
            'organization_type': 'Agriculture / Farming',
            'city': 'Kargil',
            'state': 'Ladakh',
            'country': 'India',
            'services': ['Organic Farming', 'Herbal Processing'],
            'departments': ['Cultivation'],
            'classification': {
                'entity_type': 'Other',
                'entity_subtype': 'Agricultural Entity',
                'confidence': 0.85,
                'reason': 'Agricultural herbs farming enterprise',
                'evidence': ['Ladakh Himalayan Agritech']
            }
        }
    },
    # 6. Lead where the best representative is Busy
    # Rajesh Patel (REP-005) in Ahmedabad / Gujarat is BUSY (13/15 capacity, availability=Busy)
    {
        'id': 'Scenario 6',
        'name': 'Lead where the best representative is Busy',
        'lead': {
            'organization_name': 'Gujarat Bulk Drug Wholesalers',
            'organization_type': 'Wholesaler',
            'city': 'Ahmedabad',
            'state': 'Gujarat',
            'country': 'India',
            'services': ['Wholesale Pharma Distribution', 'Bulk Drug Supply'],
            'departments': ['Distribution', 'Logistics'],
            'classification': {
                'entity_type': 'Wholesaler',
                'entity_subtype': 'Pharmaceutical Wholesaler & Stockist',
                'confidence': 0.90,
                'reason': 'Bulk pharmaceutical stockist in Ahmedabad',
                'evidence': ['Gujarat Bulk Drug Wholesalers']
            }
        }
    },
    # 7. Lead where the best representative is Unavailable
    # Rohan Mehra (REP-007) is UNAVAILABLE in Delhi with Hospital/Oncology/Cardiology
    {
        'id': 'Scenario 7',
        'name': 'Lead where the best representative is Unavailable',
        'lead': {
            'organization_name': 'Delhi Oncology & Heart Institute',
            'organization_type': 'Hospital',
            'city': 'New Delhi',
            'state': 'Delhi',
            'country': 'India',
            'services': ['Oncology', 'Cardiology'],
            'departments': ['Cancer Institute', 'Cardiology'],
            'classification': {
                'entity_type': 'Hospital',
                'entity_subtype': 'Specialty Hospital',
                'confidence': 0.92,
                'reason': 'Oncology and cardiology hospital in New Delhi',
                'evidence': ['Delhi Oncology & Heart Institute']
            }
        }
    },
    # 8. Lead where representative is at full capacity
    # Ananya Roy (REP-006) in Kolkata / West Bengal is at FULL CAPACITY (10/10 capacity)
    {
        'id': 'Scenario 8',
        'name': 'Lead where representative is at full capacity',
        'lead': {
            'organization_name': 'Kolkata Diagnostic & Polyclinic',
            'organization_type': 'Clinic',
            'city': 'Kolkata',
            'state': 'West Bengal',
            'country': 'India',
            'services': ['General Outpatient', 'Diagnostic Tests'],
            'departments': ['Pathology', 'Outpatient'],
            'classification': {
                'entity_type': 'Clinic',
                'entity_subtype': 'Outpatient Clinic',
                'confidence': 0.88,
                'reason': 'Local outpatient clinic in Kolkata',
                'evidence': ['Kolkata Diagnostic & Polyclinic']
            }
        }
    }
]

print("=== EXECUTING LIVE AGENT 4 TESTS THROUGH API/UI BACKEND ===\n")

results = []
for sc in scenarios:
    res = post_json('assign', sc['lead'])
    results.append({
        'id': sc['id'],
        'name': sc['name'],
        'lead_name': sc['lead']['organization_name'],
        'location': f"{sc['lead']['city'] or 'Not specified'}, {sc['lead']['state'] or ''}".strip(', '),
        'classification': sc['lead']['classification']['entity_type'],
        'assigned_rep': res['representative_name'],
        'match_score': res['match_score'],
        'loc_score': res['location_match_score'],
        'exp_score': res['expertise_match_score'],
        'work_score': res['workload_score'],
        'avail_score': res['availability_score'],
        'assigned': res['assigned'],
        'explanation': res['assignment_explanation'],
        'rep_workload': f"{res['rep_current_workload']}/{res['rep_max_capacity']}" if res['rep_max_capacity'] else 'N/A'
    })

# Scenario 9: Multiple leads processed together to verify workload balancing
print("=== SCENARIO 9: MULTIPLE LEADS WORKLOAD BALANCING ===")
batch_leads = [
    {
        'organization_name': f'Bengaluru Multispecialty Hospital {i+1}',
        'organization_type': 'Hospital',
        'city': 'Bengaluru',
        'state': 'Karnataka',
        'country': 'India',
        'services': ['Oncology', 'Cardiology', 'Clinical Trials'],
        'departments': ['Cancer Center'],
        'classification': {
            'entity_type': 'Hospital',
            'entity_subtype': 'Tertiary Hospital',
            'confidence': 0.90,
            'reason': 'Hospital in Bengaluru',
            'evidence': []
        }
    }
    for i in range(4)
]
batch_res = post_json('assign-batch', batch_leads)
batch_results = []
for idx, item in enumerate(batch_res, 1):
    a = item['assignment']
    batch_results.append({
        'lead': item['organization_name'],
        'rep': a['representative_name'],
        'match_score': a['match_score'],
        'loc_score': a['location_match_score'],
        'exp_score': a['expertise_match_score'],
        'work_score': a['workload_score'],
        'avail_score': a['availability_score'],
        'rep_workload': f"{a['rep_current_workload']}/{a['rep_max_capacity']}"
    })

with open("scratch/agent4_live_results.json", "w") as f:
    json.dump({
        'scenarios': results,
        'scenario_9_batch': batch_results
    }, f, indent=2)

print("Tests successfully executed and dumped to scratch/agent4_live_results.json")
