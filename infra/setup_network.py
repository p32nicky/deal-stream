"""Create (once) a free VCN with internet gateway and a public subnet. Prints the subnet OCID."""
import oci

cfg = oci.config.from_file()
comp = cfg["tenancy"]
net = oci.core.VirtualNetworkClient(cfg)
NAME = "deal-stream-vcn"

vcn = next((v for v in net.list_vcns(comp, display_name=NAME).data if v.lifecycle_state == "AVAILABLE"), None)
if not vcn:
    vcn = net.create_vcn(oci.core.models.CreateVcnDetails(
        compartment_id=comp, display_name=NAME, cidr_blocks=["10.0.0.0/16"], dns_label="dealstream")).data
    vcn = oci.wait_until(net, net.get_vcn(vcn.id), "lifecycle_state", "AVAILABLE").data
print("VCN", vcn.id)

igw = next(iter(net.list_internet_gateways(comp, vcn_id=vcn.id).data), None)
if not igw:
    igw = net.create_internet_gateway(oci.core.models.CreateInternetGatewayDetails(
        compartment_id=comp, vcn_id=vcn.id, is_enabled=True, display_name="deal-stream-igw")).data
    igw = oci.wait_until(net, net.get_internet_gateway(igw.id), "lifecycle_state", "AVAILABLE").data

rt = net.get_route_table(vcn.default_route_table_id).data
if not any(r.network_entity_id == igw.id for r in rt.route_rules):
    net.update_route_table(rt.id, oci.core.models.UpdateRouteTableDetails(route_rules=rt.route_rules + [
        oci.core.models.RouteRule(destination="0.0.0.0/0", destination_type="CIDR_BLOCK", network_entity_id=igw.id)]))

sub = next(iter(net.list_subnets(comp, vcn_id=vcn.id).data), None)
if not sub:
    sub = net.create_subnet(oci.core.models.CreateSubnetDetails(
        compartment_id=comp, vcn_id=vcn.id, cidr_block="10.0.0.0/24", display_name="deal-stream-public",
        dns_label="pub", prohibit_public_ip_on_vnic=False)).data
    sub = oci.wait_until(net, net.get_subnet(sub.id), "lifecycle_state", "AVAILABLE").data
print("SUBNET", sub.id)
