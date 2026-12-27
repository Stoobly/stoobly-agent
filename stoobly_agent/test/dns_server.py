"""Minimal DNS server that answers A queries for the given hostnames and refuses the rest."""
import argparse
import socketserver


class Handler(socketserver.BaseRequestHandler):

    def handle(self):
        import dns.message
        import dns.rcode
        import dns.rdatatype
        import dns.rrset

        data, sock = self.request
        query = dns.message.from_wire(data)
        question = query.question[0]
        response = dns.message.make_response(query)
        address = self.server.records.get(question.name.to_text(omit_final_dot=True).lower())
        if address is None:
            response.set_rcode(dns.rcode.REFUSED)
        elif question.rdtype == dns.rdatatype.A:
            response.answer.append(dns.rrset.from_text(question.name, 0, 'IN', 'A', address))
        sock.sendto(response.to_wire(), self.client_address)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('records', nargs='+', metavar='hostname=address')
    args = parser.parse_args()

    with socketserver.ThreadingUDPServer(('0.0.0.0', 53), Handler) as server:
        server.records = dict(record.split('=', 1) for record in args.records)
        server.serve_forever()
