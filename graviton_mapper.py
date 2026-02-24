import boto3
import json
from typing import Optional, Dict, List
from pathlib import Path

class GravitonMapper:
    def __init__(self, region: str = 'us-east-1', rules_file: str = 'mapping_rules.json', service_type: str = 'ec2', engine: str = None):
        self.region = region
        self.service_type = service_type.lower()
        self.engine = engine
        self.pricing_client = boto3.client('pricing', region_name='us-east-1')
        self.ec2_client = boto3.client('ec2', region_name=region)
        self.rules = self._load_rules(rules_file)
        
        # Validate engine for RDS
        if self.service_type == 'rds' and self.engine:
            graviton_compatible = ['postgres', 'mysql', 'mariadb', 'aurora-mysql', 'aurora-postgresql']
            if self.engine.lower() not in graviton_compatible:
                raise ValueError(f"Engine '{self.engine}' does not support Graviton instances")
        
    def _get_instance_details(self, instance_type: str) -> Optional[Dict]:
        """Get instance details from AWS Pricing API"""
        try:
            if self.service_type == 'ec2':
                filters = [
                    {'Type': 'TERM_MATCH', 'Field': 'instanceType', 'Value': instance_type},
                    {'Type': 'TERM_MATCH', 'Field': 'location', 'Value': self._get_location_name()},
                    {'Type': 'TERM_MATCH', 'Field': 'operatingSystem', 'Value': 'Linux'},
                    {'Type': 'TERM_MATCH', 'Field': 'tenancy', 'Value': 'Shared'},
                    {'Type': 'TERM_MATCH', 'Field': 'capacitystatus', 'Value': 'Used'}
                ]
                service_code = 'AmazonEC2'
            else:  # rds
                filters = [
                    {'Type': 'TERM_MATCH', 'Field': 'instanceType', 'Value': instance_type},
                    {'Type': 'TERM_MATCH', 'Field': 'location', 'Value': self._get_location_name()},
                    {'Type': 'TERM_MATCH', 'Field': 'deploymentOption', 'Value': 'Single-AZ'}
                ]
                if self.engine:
                    engine_map = {
                        'postgres': 'PostgreSQL',
                        'mysql': 'MySQL',
                        'mariadb': 'MariaDB',
                        'aurora-mysql': 'Aurora MySQL',
                        'aurora-postgresql': 'Aurora PostgreSQL'
                    }
                    filters.append({
                        'Type': 'TERM_MATCH',
                        'Field': 'databaseEngine',
                        'Value': engine_map.get(self.engine.lower(), self.engine)
                    })
                service_code = 'AmazonRDS'
            
            response = self.pricing_client.get_products(
                ServiceCode=service_code,
                Filters=filters,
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
        # Strip db. prefix for RDS
        clean_type = instance_type.replace('db.', '')
        parts = clean_type.split('.')
        if len(parts) != 2:
            return None
        
        family, size = parts[0], parts[1]
        mapping_key = f"{self.service_type}_instance_family_mappings"
        graviton_family = self.rules.get(mapping_key, {}).get(family)
        
        if not graviton_family:
            return None
        
        # Add db. prefix back for RDS
        if self.service_type == 'rds':
            return f"db.{graviton_family}.{size}"
        return f"{graviton_family}.{size}"
    
    def _check_vcpu_limit(self, instance_type: str, graviton_instance: str, instance_details: Dict) -> Dict:
        """Check if Graviton instance exceeds vCPU limits"""
        attributes = instance_details.get('product', {}).get('attributes', {})
        vcpu = int(attributes.get('vcpu', 0))
        
        # Strip db. prefix for family lookup
        clean_graviton = graviton_instance.replace('db.', '')
        graviton_family = clean_graviton.split('.')[0]
        generation = self.rules['graviton_generations'].get(graviton_family)
        
        if generation:
            vcpu_limit = self.rules['graviton_vcpu_limits'].get(generation, 192)
            if vcpu > vcpu_limit:
                # Suggest Graviton4 if exceeds limit
                graviton4_limit = self.rules['graviton_vcpu_limits'].get('graviton4', 192)
                suggestion = None
                if vcpu <= graviton4_limit and generation != 'graviton4':
                    # Find Graviton4 equivalent
                    family_base = graviton_family.rstrip('gd')  # Remove 'g' or 'gd'
                    graviton4_family = f"{family_base[0]}8g"  # e.g., m6g -> m8g, r7g -> r8g
                    if graviton4_family in self.rules['graviton_generations']:
                        size = clean_graviton.split('.')[1]
                        suggestion = f"db.{graviton4_family}.{size}" if self.service_type == 'rds' else f"{graviton4_family}.{size}"
                
                return {
                    'exceeds_limit': True,
                    'vcpu': vcpu,
                    'limit': vcpu_limit,
                    'generation': generation,
                    'suggestion': suggestion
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
            reason = f"Exceeds {vcpu_check['generation']} vCPU limit ({vcpu_check['vcpu']} > {vcpu_check['limit']})"
            if vcpu_check.get('suggestion'):
                reason += f". Consider {vcpu_check['suggestion']} (Graviton4, up to 192 vCPUs)"
            
            return {
                'source': instance_type,
                'target': graviton_instance,
                'available': False,
                'reason': reason,
                'vcpu': vcpu_check['vcpu'],
                'vcpu_limit': vcpu_check['limit'],
                'suggestion': vcpu_check.get('suggestion')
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
    # EC2 example
    ec2_mapper = GravitonMapper(region='ap-southeast-1', service_type='ec2')
    result = ec2_mapper.map_to_graviton('r5.12xlarge')
    print("EC2 Mapping:")
    print(json.dumps(result, indent=2))
    
    # RDS example with PostgreSQL
    rds_mapper = GravitonMapper(region='ap-southeast-1', service_type='rds', engine='aurora-postgresql')
    result = rds_mapper.map_to_graviton('db.r5.12xlarge')
    print("RDS Mapping:")
    print(json.dumps(result, indent=2))
