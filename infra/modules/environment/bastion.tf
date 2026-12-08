# AMI más reciente de Amazon Linux 2023 (x86_64), vía parámetro SSM público.
data "aws_ssm_parameter" "al2023" {
  name = "/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-x86_64"
}

# Key pair del bastión: tu llave PÚBLICA (var.bastion_public_key, no es sensible).
resource "aws_key_pair" "bastion" {
  key_name   = "${local.name_prefix}-bastion-key"
  public_key = var.bastion_public_key

  tags = { Name = "${local.name_prefix}-bastion-key" }
}

resource "aws_instance" "bastion" {
  ami                         = data.aws_ssm_parameter.al2023.value
  instance_type               = "t3.micro"
  subnet_id                   = aws_subnet.public[0].id
  vpc_security_group_ids      = [aws_security_group.bastion.id]
  key_name                    = aws_key_pair.bastion.key_name
  associate_public_ip_address = true # la subred pública no asigna IP automática

  root_block_device {
    volume_size = 8
    encrypted   = true
  }

  lifecycle {
    # No recrear el bastión solo porque salga una AMI de AL2023 más nueva.
    ignore_changes = [ami]
  }

  tags = { Name = "${local.name_prefix}-bastion" }
}
