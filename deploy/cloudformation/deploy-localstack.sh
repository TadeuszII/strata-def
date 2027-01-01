#!/usr/bin/env bash
# Deploys the four strata-def stacks to a clean LocalStack. Everything specific to LocalStack is
# here; the templates work unchanged on real AWS. Usage and requirements: README.md in this folder.
set -euo pipefail

## Address of the LocalStack gateway, used by every aws command.
export AWS_ENDPOINT_URL=http://localhost:4566
## Region of the stacks; matches the default availability zones of network.yaml.
export AWS_DEFAULT_REGION=eu-central-1
## Test credentials, which LocalStack accepts. They give access to nothing on real AWS.
export AWS_ACCESS_KEY_ID=test
export AWS_SECRET_ACCESS_KEY=test

## Folder of this script and of the templates.
TEMPLATE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
## Root of the repository, the build context of the image.
REPO_ROOT="$(cd "$TEMPLATE_DIR/../.." && pwd)"
## Value of the Owner tag of every resource.
OWNER="${OWNER:-TadeuszII}"
## Tag of the image: the current commit, with "-dirty" when the working tree has changes.
IMAGE_TAG="$(git -C "$REPO_ROOT" describe --always --dirty --exclude '*')"

#### Stops the script when a strata-def stack already exists.
#### Needs a running LocalStack.
#### Lists the stacks, because updates are limited in LocalStack and stacks are only created anew.
#### Returns nothing; exits with 1 and a message when a stack is found.
require_clean_localstack() {
    ## Names of the existing strata-def stacks, empty when there are none.
    local existing
    existing="$(aws cloudformation describe-stacks \
        --query "Stacks[?starts_with(StackName, 'strata-def-')].StackName" --output text)"
    ### Some stack exists: explain how to start again and stop.
    if [[ -n "$existing" ]]; then
        echo "Stacks already exist: $existing" >&2
        echo "Restart LocalStack to get an empty account (see README.md), then run this script again." >&2
        exit 1
    fi
}

#### Creates one stack and waits until it is complete.
#### Needs $1: name of the template and of the stack without "strata-def-"; further arguments:
#### template parameters as Name=value.
#### Adds the Owner parameter and allows the stack to create IAM roles.
#### Returns nothing; a failed stack stops the script.
create_stack() {
    ## Short name of the stack, e.g. "network".
    local name="$1"
    shift
    aws cloudformation deploy \
        --stack-name "strata-def-$name" \
        --template-file "$TEMPLATE_DIR/$name.yaml" \
        --capabilities CAPABILITY_IAM \
        --parameter-overrides "Owner=$OWNER" "$@"
}

#### Reads one output of a stack.
#### Needs $1: stack name; $2: output key.
#### Returns the value on standard output.
stack_output() {
    aws cloudformation describe-stacks --stack-name "$1" \
        --query "Stacks[0].Outputs[?OutputKey=='$2'].OutputValue" --output text
}

#### Builds the application image and pushes it to the ECR repository of the registry stack.
#### Needs the registry stack and the variables REPO_ROOT and IMAGE_TAG.
#### Returns nothing.
push_image() {
    ## Full name of the image in ECR, with its tag.
    local image
    image="$(stack_output strata-def-registry AppRepositoryUri):$IMAGE_TAG"
    docker build -f "$REPO_ROOT/deploy/docker/app.Dockerfile" -t "$image" "$REPO_ROOT"
    docker push "$image"
}

require_clean_localstack
create_stack network
create_stack registry
create_stack data
push_image
create_stack app "ImageTag=$IMAGE_TAG"
# LocalStack serves every load balancer on its gateway port, not on the listener port 80.
echo "Load balancer: http://$(stack_output strata-def-app LoadBalancerDnsName):4566"
