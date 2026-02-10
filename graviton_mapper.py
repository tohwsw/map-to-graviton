import boto3
import json
from typing import Optional, Dict, List
from pathlib import Path

class GravitonMapper:
    def __init__(self, region: str = 'us-east-1', rules_file: str = 'mapping_rules.json'):
        self.region = region
        self.pricing_client = boto3.client('pricing', region_name='us-east-1')
        self.ec2_client = boto3.client('ec2', region_name=region)
        self.rules = self._load_rules(rules_file)
        
    def _get_instance_details(self, instance_type: str) -> Optional[Dict]:
        """Get instance details from AWS Pricing API"""
        try:
            response = self.pricing_client.get_products(
                ServiceCode='AmazonEC2',
                Filters=[
                    {'Type': 'TERM_MATCH', 'Field': 'instanceType', 'Value': instance_type},
                    {'Type': 'TERM_MATCH', 'Field': 'location', 'Value': self._get_location_name()},
                    {'Type': 'TERM_MATCH', 'Field': 'operatingSystem', 'Value': 'Linux'},
                    {'Type': 'TERM_MATCH', 'Field': 'tenancy', 'Value': 'Shared'},
                    {'Type': 'TERM_MATCH', 'Field': 'capacitystatus', 'Value': 'Used'}
                ],
                MaxResults=1
            )
            
            if response['PriceList']:
                return json.loads(response['PriceList'][0])
            return None
        except Exception as e:
            print(f"Error fetching instance details: {e}")
            return None
    
    def _load_rules(self, rules_file: str) -> Dict:
        """Load mapping rules from JSON file"""
        rules_path = Path(__file__).parent / rules_file
        with open(rules_path, 'r') as f:
            return json.load(f)
    
    def _get_location_name(self) -> str:
        """Map region code to pricing API location name"""
        region_map = {
            'us-east-1': 'US East (N. Virginia)',
            'us-east-2': 'US East (Ohio)',
            'us-west-1': 'US West (N. California)',
            'us-west-2': 'US West (Oregon)',
            'eu-west-1': 'EU (Ireland)',
            'eu-central-1': 'EU (Frankfurt)',
            'ap-southeast-1': 'Asia Pacific (Singapore)',
            'ap-northeast-1': 'Asia Pacific (Tokyo)',
        }
        return region_map.get(self.region, 'US East (N. Virginia)')
    
    def _apply_mapping_rules(self, instance_type: str, instance_details: Dict) -> Optional[str]:
        """Apply rules to map x86 instance to Graviton equivalent"""
        parts = instance_type.split('.')
        if len(parts) != 2:
            return None
        
        family, size = parts[0], parts[1]
        graviton_family = self.rules['instance_family_mappings'].get(family)
        
        if not graviton_family:
            return None
        
        return f"{graviton_family}.{size}"
    
    def _check_vcpu_limit(self, instance_type: str, graviton_instance: str, instance_details: Dict) -> Dict:
        """Check if Graviton instance exceeds vCPU limits"""
        attributes = instance_details.get('product', {}).get('attributes', {})
        vcpu = int(attributes.get('vcpu', 0))
        
        graviton_family = graviton_instance.split('.')[0]
        generation = self.rules['graviton_generations'].get(graviton_family)
        
        if generation:
            vcpu_limit = self.rules['graviton_vcpu_limits'].get(generation, 192)
            if vcpu > vcpu_limit:
                return {
                    'exceeds_limit': True,
                    'vcpu': vcpu,
                    'limit': vcpu_limit,
                    'generation': generation
                }
        
        return {'exceeds_limit': False}
    
    def map_to_graviton(self, instance_type: str) -> Dict:
        """Map x86 instance to Graviton instance"""
        # Check if source instance exists
        source_details = self._get_instance_details(instance_type)
        if not source_details:
            return {
                'source': instance_type,
                'target': None,
                'available': False,
                'reason': 'Source instance not available in region'
            }
        
        # Apply mapping rules
        graviton_instance = self._apply_mapping_rules(instance_type, source_details)
        if not graviton_instance:
            return {
                'source': instance_type,
                'target': None,
                'available': False,
                'reason': 'No Graviton mapping rule found'
            }
        
        # Check vCPU limits
        vcpu_check = self._check_vcpu_limit(instance_type, graviton_instance, source_details)
        if vcpu_check['exceeds_limit']:
            return {
                'source': instance_type,
                'target': graviton_instance,
                'available': False,
                'reason': f"Exceeds {vcpu_check['generation']} vCPU limit ({vcpu_check['vcpu']} > {vcpu_check['limit']})",
                'vcpu': vcpu_check['vcpu'],
                'vcpu_limit': vcpu_check['limit']
            }
        
        # Check if Graviton instance exists in region
        graviton_details = self._get_instance_details(graviton_instance)
        if not graviton_details:
            return {
                'source': instance_type,
                'target': graviton_instance,
                'available': False,
                'reason': 'Graviton instance not available in region'
            }
        
        return {
            'source': instance_type,
            'target': graviton_instance,
            'available': True,
            'source_details': source_details.get('product', {}).get('attributes', {}),
            'target_details': graviton_details.get('product', {}).get('attributes', {})
        }


# Example usage
if __name__ == '__main__':
    mapper = GravitonMapper(region='ap-southeast-1')
    result = mapper.map_to_graviton('r6i.xlarge')
    print(json.dumps(result, indent=2))
